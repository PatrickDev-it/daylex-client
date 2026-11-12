"""Seven-variant memory validation and equal screening, with production held off."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy import production_hold
from deploy import q8_lab as lab
from deploy import qseries_probe as probe

ROOT = Path('/srv/paperagent/experiments/qseries-20261105')
RUN = ROOT / 'comparativo/screening'
PLAN = ROOT / 'comparativo/benchmark-plan.json'
EXECUTION = ROOT / 'execution-manifest.json'
PROTECTION = Path('/etc/needrestart/conf.d/99-paperagent-qseries-experiment.conf')
PROTECTION_TEXT = ('# Temporary Qseries experiment protection; removed by its restore guard.\n'
                   '$nrconf{override_rc}->{qr(^paperagent-(?:qseries-.*|priority)\\.service$)} = 0;\n')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def phase(label, **details):
    lab.record('progress', {'phase': label, 'time': time.time(), **details})
    print(label, json.dumps(details), flush=True)


def require_hold():
    if not production_hold.held():
        raise RuntimeError('User-requested persistent production hold is missing')
    if any(lab.active(u) for u in production_hold.UNITS):
        raise RuntimeError('Production must remain off')


def verify_inputs(plan, *, weights=False):
    require_hold()
    protocol = json.loads(EXECUTION.read_text())
    for path, expected in protocol['files'].items():
        if digest(Path(path)) != expected:
            raise RuntimeError('Frozen execution dependency changed: ' + path)
    expected = plan['stages']['screening']['cases_sha256']
    if digest(RUN / 'cases.json') != expected or digest(ROOT / 'evals/q8_quality.py') != plan['verifier_sha256']:
        raise RuntimeError('Frozen cases or verifier changed')
    manifest = json.loads((RUN / 'manifest.json').read_text())
    if digest(Path('/opt/paperagent/legal/legal.sqlite')) != manifest['db_sha256']:
        raise RuntimeError('Legal corpus changed')
    if weights:
        for row in plan['models']:
            path = Path(row['path'])
            if path.stat().st_size != row['bytes'] or digest(path) != row['sha256']:
                raise RuntimeError('Model identity differs: ' + row['variant'])
    return expected


def freeze_execution():
    require_hold()
    if EXECUTION.exists():
        raise RuntimeError('Execution manifest already frozen')
    paths = [PLAN, RUN / 'cases.json', RUN / 'manifest.json', production_hold.HOLD,
             lab.BUILD / 'llama-server']
    paths += sorted((ROOT / 'deploy').glob('*.py'))
    paths += sorted((ROOT / 'evals').glob('*.py'))
    paths += sorted((lab.API / 'paperagent_server').rglob('*.py'))
    data = {'time': time.time(), 'production_policy': 'held_off_until_validated_specialization',
            'log_verbosity': 4,
            'files': {str(path): digest(path) for path in paths},
            'memory_probe': {'prompt_tokens': 2048, 'generated_tokens_max': 32, 'allocated_context': 32768,
                             'minimum_gpu_free_mib': 1024, 'swap_kib_max': 0},
            'quality_cases_per_variant': 192, 'api_limits_unchanged': True,
            'memory_probe_is_not_accuracy': True, 'automatic_promotion': False}
    with EXECUTION.open('x') as stream:
        json.dump(data, stream, indent=2)
    print('EXECUTION_FROZEN', len(paths), digest(EXECUTION), flush=True)


def restore():
    with (RUN / 'restore.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            lab.restore()
            require_hold()
            restored = json.loads((RUN / 'restored.json').read_text())
            if restored['config_drift']:
                raise RuntimeError('Production configuration drift')
            if any(lab.active(unit) for unit in lab.LAB_UNITS):
                raise RuntimeError('Laboratory services survived restoration')
        finally:
            lab.remove_owned_file(PROTECTION, PROTECTION_TEXT)


def finish():
    if lab.active(lab.name('guard')):
        lab.stop(lab.name('guard'))
    elif (RUN / 'initial-state.json').exists():
        restore()
    require_hold()


def guarded_offline():
    require_hold()
    if PROTECTION.exists():
        raise RuntimeError('Maintenance protection already exists; inspect ownership')
    PROTECTION.write_text(PROTECTION_TEXT)
    subprocess.run(['perl', '-c', str(PROTECTION)], check=True)
    entry = lab.PYTHON + ' ' + str(Path(__file__).resolve()) + ' restore'
    lab.offline(restore_command=entry)


def start_model(plan, row):
    verify_inputs(plan)
    log = RUN / (lab.name('model') + '.log')
    offset = log.stat().st_size if log.exists() else 0
    spec = plan['runtime']
    logging = json.loads(EXECUTION.read_text())['log_verbosity']
    command = [spec['binary'], '--model', row['path'], *spec['args'], '--verbosity', str(logging)]
    props = tuple(k + '=' + v for k, v in spec['systemd_properties'].items() if k != 'MemoryMax')
    started = time.monotonic()
    lab.start_model(Path(row['path']), command, memory=spec['systemd_properties']['MemoryMax'], props=props)
    return started, offset


def restoration_probe():
    phase('restoration_probe')
    guarded_offline()
    finish()
    require_hold()
    if PROTECTION.exists():
        raise RuntimeError('Temporary protection was not removed')
    # Explicit start attempts must be rejected by the persistent unit conditions, without loading a model.
    for name in production_hold.UNITS:
        subprocess.run(['systemctl', 'start', name], check=True)
    require_hold()
    lab.record('restoration-probe', {'time': time.time(), 'passed': True, 'production_stays_off': True,
                                     'start_attempts_blocked': True, 'temporary_protection_removed': True})


def run_memory(plan):
    phase('memory_validation')
    guarded_offline()
    try:
        for row in plan['models']:
            phase('memory_' + row['variant'])
            started, offset = start_model(plan, row)
            verdict = probe.probe(row['variant'], started, offset)
            print('MEMORY_PASSED', row['variant'], json.dumps(verdict), flush=True)
    finally:
        finish()
    verify_inputs(plan)
    lab.record('memory-complete', {'time': time.time(), 'variants': [r['variant'] for r in plan['models']],
                                   'production_stays_off': True})


def evaluate(plan, row):
    variant = row['variant']
    target = RUN / variant
    if target.exists():
        raise RuntimeError('Quality results already exist; no implicit repeat or merge')
    started, _ = start_model(plan, row)
    # The memory pilot is separate; start this quality run with a fresh model and empty slot cache.
    lab.api()
    stop = threading.Event()
    monitor = threading.Thread(target=probe.monitor, args=(stop, RUN / ('resources-' + variant + '.jsonl')), daemon=True)
    monitor.start()
    try:
        with (RUN / ('evaluation-' + variant + '.log')).open('x') as log:
            command = ['systemd-run', '--wait', '--pipe', '--collect', '--unit=' + lab.name('eval'),
                       '--property=MemoryMax=8G', '--property=Requires=' + lab.name('guard') + '.service',
                       '--property=WorkingDirectory=' + str(ROOT),
                       '--property=Environment=PYTHONPATH=' + str(ROOT) + ':' + str(lab.API),
                       lab.PYTHON, '-m', 'evals.q8_quality', 'measure', '--root', str(RUN), '--variant', variant]
            subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
    finally:
        stop.set()
        monitor.join(timeout=10)
    rows = [json.loads(line) for line in (target / 'results.jsonl').read_text().splitlines()]
    cases = json.loads((RUN / 'cases.json').read_text())
    if len(rows) != len(cases) or {r['id'] for r in rows} != {c['id'] for c in cases}:
        raise RuntimeError('Incomplete or duplicate screening observations')
    verify_inputs(plan)
    if any('ConnectError' in r.get('exception', '') for r in rows):
        raise RuntimeError('Infrastructure connection failures; raw results preserved')
    lab.record('completed-' + variant, {'time': time.time(), 'n': len(rows), 'passed': sum(r['passed'] for r in rows),
                                       'raw_sha256': digest(target / 'results.jsonl'), 'elapsed_seconds': time.monotonic() - started})


def main(action):
    require_hold()
    if os.geteuid() != 0 or not lab.API.is_dir():
        raise RuntimeError('Dedicated server, root required')
    os.environ['PYTHONPATH'] = str(ROOT) + ':' + str(lab.API)
    with (RUN / 'pipeline.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(lab.active(u) for u in (lab.name('guard'), 'paperagent-q8-guard', 'apt-daily-upgrade')):
            raise RuntimeError('Another experiment or system maintenance is active')
        plan = json.loads(PLAN.read_text())
        if shutil.disk_usage(ROOT).free < 20_000_000_000:
            raise RuntimeError('Disk reserve unavailable')
        verify_inputs(plan, weights=True)
        if action == 'screen' and not (RUN / 'memory-complete.json').exists():
            raise RuntimeError('Memory and restoration validation must complete first')
        lab.prepare()
        try:
            if action == 'validate':
                restoration_probe()
                run_memory(plan)
                phase('validated_production_held_off')
            else:
                guarded_offline()
                for row in plan['models']:
                    phase('evaluation_' + row['variant'])
                    evaluate(plan, row)
                subprocess.run([lab.PYTHON, '-m', 'evals.qseries_compare', '--root', str(RUN), '--plan', str(PLAN)], check=True)
                phase('screening_complete')
        except BaseException:
            lab.record(action + '-error', {'time': time.time(), 'traceback': traceback.format_exc()})
            raise
        finally:
            finish()
            phase('held_off_after_' + action, error=(RUN / (action + '-error.json')).exists())


def launch(action):
    require_hold()
    unit = lab.name('validation' if action == 'validate' else 'pipeline')
    if any(lab.active(lab.name(k)) for k in ('validation', 'pipeline', 'guard', 'model', 'api')):
        raise RuntimeError('An experiment is already running')
    # systemd refuses duplicate names; this launcher never stops an existing controller.
    subprocess.run(['systemd-run', '--unit=' + unit, '--collect', '--property=MemoryMax=4G',
                    '--property=RuntimeMaxSec=108000', '--property=TimeoutStopSec=900',
                    '--property=WorkingDirectory=' + str(ROOT),
                    '--property=Environment=PYTHONPATH=' + str(ROOT) + ':' + str(lab.API),
                    '--property=StandardOutput=append:' + str(RUN / (action + '.log')),
                    '--property=StandardError=append:' + str(RUN / (action + '.log')),
                    '--property=ExecStopPost=' + lab.PYTHON + ' -m deploy.qseries_pipeline finish',
                    lab.PYTHON, '-m', 'deploy.qseries_pipeline', action], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('freeze', 'validate', 'screen', 'restore', 'finish', 'launch-validation', 'launch-screening'))
    action = parser.parse_args().action
    lab.configure(RUN, 'paperagent-qseries')
    if action == 'freeze':
        freeze_execution()
    elif action in ('restore', 'finish'):
        globals()[action]()
    elif action.startswith('launch-'):
        launch('validate' if action == 'launch-validation' else 'screen')
    else:
        main(action)
