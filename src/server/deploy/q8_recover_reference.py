"""Repeat the infrastructure-interrupted reference, preserving every original result."""
from __future__ import annotations

import argparse
import fcntl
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
from deploy import q8_lab as lab
from deploy import q8_pipeline as pipeline

ROOT = lab.ROOT
ARCHIVE = ROOT / 'reference-interrupted-needrestart'
PROTECTION = Path('/etc/needrestart/conf.d/99-paperagent-q8-experiment.conf')
PROTECTION_TEXT = (
    '# Temporary Q8 experiment protection; removed by its restore guard.\n'
    '$nrconf{override_rc}->{qr(^paperagent-(?:q8-.*|priority)\\.service$)} = 0;\n'
)
FROZEN = {
    'cases.json': '5a707ea14bc498b51c165780b810a07b6b28c24ec4685b1145635fe68fed75c1',
    'evals/q8_quality.py': '1918f6d9e8a2ede6080ff1c417ea598587ebc090f6f1f116848f68252f8ee318',
    'evals/q8_compare.py': '6c2d923469db0c68ad512da07a10f08ab68992dbe82f77699bdb7c6b04d19e57',
    'baseline/results.jsonl': '237b4cc4e0cd746e0f17b74546d1c394af49ad37ed603735a7755b59ee61ef8f',
    'candidate/results.jsonl': '84e365240fd8bb21e4688989041d72556268db1f1abcb888e37edcaf511eb1d7',
}


def verify_frozen():
    for name, expected in FROZEN.items():
        if pipeline.hash_file(ROOT / name) != expected:
            raise RuntimeError('Frozen artifact changed: ' + name)


def public_probe():
    lab.public_probe()


def remove_protection():
    lab.remove_owned_file(PROTECTION, PROTECTION_TEXT)


def restore():
    # Guard owns cleanup even when the recovery controller exits unexpectedly.
    try:
        lab.restore()
        public_probe()
    finally:
        remove_protection()


def archive_interrupted():
    if ARCHIVE.exists():
        raise RuntimeError('Recovery already prepared; inspect before any further attempt')
    rows = [json.loads(line) for line in (ROOT / 'q8-reference/results.jsonl').read_text().splitlines()]
    if len(rows) != 96 or sum('ConnectError' in r.get('exception', '') for r in rows) != 38:
        raise RuntimeError('Unexpected interrupted reference; refusing automatic archival')
    ARCHIVE.mkdir()
    for name in ('comparison.json', 'progress.json', 'restored.json', 'resources.csv',
                 'evaluation-q8-reference.log', 'paperagent-q8-api.log', 'paperagent-q8-model.log'):
        shutil.copy2(ROOT / name, ARCHIVE / name)
    shutil.move(str(ROOT / 'q8-reference'), str(ARCHIVE / 'q8-reference'))
    lab.record('reference-recovery-archive', {
        'time': time.time(), 'path': str(ARCHIVE), 'cause': 'needrestart during unattended-upgrades',
        'files': {str(p.relative_to(ARCHIVE)): pipeline.hash_file(p)
                  for p in ARCHIVE.rglob('*') if p.is_file()},
        'policy': 'Repeat all 96 unchanged cases once; never merge attempts or discard failed scores.'})


def main():
    if os.geteuid() != 0 or not lab.API.is_dir():
        raise RuntimeError('Dedicated server, root required')
    os.environ['PYTHONPATH'] = str(ROOT) + ':' + str(lab.API)
    with (ROOT / 'reference-recovery.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(lab.active(u) for u in ('paperagent-q8-pipeline', 'paperagent-q8-guard',
                                      'paperagent-q8-api', 'paperagent-q8-model', 'apt-daily-upgrade')):
            raise RuntimeError('Another experiment or maintenance is active')
        verify_frozen()
        public_probe()
        if PROTECTION.exists():
            raise RuntimeError('Protection file already exists; inspect ownership')
        archive_interrupted()
        PROTECTION.write_text(PROTECTION_TEXT)
        stop_monitor = threading.Event()
        monitor_thread = threading.Thread(target=pipeline.monitor, args=(stop_monitor,), daemon=True)
        error = False
        try:
            subprocess.run(['perl', '-c', str(PROTECTION)], check=True)
            pipeline.phase('q8_reference_recovery_start', archived_attempt=str(ARCHIVE))
            # Restore uses this wrapper so the temporary maintenance policy cannot survive the guard.
            lab.offline(restore_command=lab.PYTHON + ' ' + str(Path(__file__).resolve()) + ' restore')
            (ROOT / 'restored.json').unlink(missing_ok=True)
            monitor_thread.start()
            lab.model(pipeline.Q8, 32, 1, 32768)
            pipeline.evaluate('q8-reference', reference=True)
            verify_frozen()
            rows = [json.loads(line) for line in (ROOT / 'q8-reference/results.jsonl').read_text().splitlines()]
            expected = {c['id'] for c in json.loads((ROOT / 'cases.json').read_text())
                        if c['flow'] in ('create', 'grounding', 'obligation_known')}
            errors = [r['id'] for r in rows if 'ConnectError' in r.get('exception', '')]
            if len(rows) != 96 or {r['id'] for r in rows} != expected or errors:
                raise RuntimeError('Incomplete reference or connection failures: ' + repr(errors))
            pipeline.command('comparison', [lab.PYTHON, '-m', 'evals.q8_compare', '--root', str(ROOT)])
            lab.record('reference-recovery-complete', {
                'time': time.time(), 'n': len(rows), 'passed': sum(r['passed'] for r in rows),
                'sha256': pipeline.hash_file(ROOT / 'q8-reference/results.jsonl'),
                'original_attempt': str(ARCHIVE), 'automatic_promotion': False})
        except BaseException:
            error = True
            lab.record('reference-recovery-error', {'time': time.time(), 'traceback': traceback.format_exc()})
            raise
        finally:
            pipeline.phase('restoring_reference_recovery', error=error)
            if lab.active('paperagent-q8-guard'):
                lab.stop('paperagent-q8-guard')
            else:
                restore()
            stop_monitor.set()
            if monitor_thread.is_alive():
                monitor_thread.join(timeout=10)
            restored = json.loads((ROOT / 'restored.json').read_text())
            if restored['config_drift'] or PROTECTION.exists():
                raise RuntimeError('Restoration requires intervention')
            public_probe()
            pipeline.phase('restored_after_reference_recovery', error=error,
                           comparison_available=(ROOT / 'reference-recovery-complete.json').exists())


def launch():
    # systemd refuses an existing name; never stop a healthy controller to replace it.
    subprocess.run([
        'systemd-run', '--unit=paperagent-q8-reference-recovery', '--collect',
        '--property=MemoryMax=2G', '--property=RuntimeMaxSec=43200', '--property=TimeoutStopSec=900',
        '--property=WorkingDirectory=' + str(ROOT),
        '--property=StandardOutput=append:' + str(ROOT / 'reference-recovery.log'),
        '--property=StandardError=append:' + str(ROOT / 'reference-recovery.log'),
        '--property=ExecStopPost=' + lab.PYTHON + ' ' + str(Path(lab.__file__).resolve()) + ' finish',
        lab.PYTHON, str(Path(__file__).resolve()), 'run'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('run', 'restore', 'probe', 'launch'))
    action = parser.parse_args().action
    {'run': main, 'restore': restore, 'probe': public_probe, 'launch': launch}[action]()
