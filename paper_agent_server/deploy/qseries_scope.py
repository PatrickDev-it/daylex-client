"""Apply the user's Q5 ceiling without rewriting an experiment already in flight."""
from __future__ import annotations

import argparse
import copy
import fcntl
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy import q8_lab as lab
from deploy import qseries_pipeline as pipeline
from evals.q8_compare import regrade
from evals.qseries_compare import analyze

ROOT = pipeline.ROOT
RUN = pipeline.RUN
SCOPE = ROOT / 'scope-q5'
STAGING = Path('/mnt/daylex-model-audit/daylex-qseries-20261105')
ALLOWED = ('original-iq3', 'ud-iq4_xs', 'ud-q4_k_m', 'ud-q5_k_m')
EXCLUDED = ('ud-q6_k', 'ud-q6_k_l', 'q8-reference')
UNIT = 'paperagent-qseries-scope-q5'


def save(name, value):
    target = SCOPE / (name + '.json')
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2))
    temporary.replace(target)


def subset(plan):
    if tuple(row['variant'] for row in plan['models']) != ALLOWED + EXCLUDED:
        raise ValueError('Unexpected original model inventory')
    result = copy.deepcopy(plan)
    result['models'] = [row for row in result['models'] if row['variant'] in ALLOWED]
    return result


def checked_file(path, directory, expected_size):
    if path.parent != directory or path.resolve() != path or not path.is_relative_to(directory):
        raise ValueError('Unapproved or redirected deletion path: ' + str(path))
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != expected_size:
        raise ValueError('Unexpected file identity: ' + str(path))
    return {'path': str(path), 'bytes': info.st_size, 'inode': info.st_ino, 'device': info.st_dev,
            'mtime_ns': info.st_mtime_ns}


def opened_targets(paths):
    paths = {str(path) for path in paths}
    opened = []
    for process in Path('/proc').glob('[0-9]*'):
        try:
            mapped = process.joinpath('maps').read_text()
            if any(' ' + target + '\n' in mapped for target in paths):
                opened.append(process.name)
            for fd in process.joinpath('fd').iterdir():
                try:
                    if os.readlink(fd) in paths:
                        opened.append(process.name)
                except FileNotFoundError:
                    pass
        except (FileNotFoundError, ProcessLookupError):
            pass
    return sorted(set(opened))


def prepare():
    pipeline.require_hold()
    if SCOPE.exists():
        raise RuntimeError('Scope already recorded; never repeat deletion blindly')
    plan = json.loads(pipeline.PLAN.read_text())
    pipeline.verify_inputs(plan)
    reduced = subset(plan)
    current = json.loads((RUN / 'current-model.json').read_text())['path']
    selected = [row for row in plan['models'] if row['variant'] in EXCLUDED]
    targets = []
    for row in selected:
        path = Path(row['path'])
        permitted = ROOT if row['variant'] != 'q8-reference' else Path('/srv/paperagent/experiments/q8-20261104')
        targets.append((path, permitted, row))
        if row['variant'] != 'q8-reference':
            targets.append((STAGING / path.name, STAGING, row))
    paths = [item[0] for item in targets]
    if Path(current) in paths or opened_targets(paths):
        raise RuntimeError('Excluded weights are currently loaded or open')
    identities = [checked_file(path, folder, row['bytes']) for path, folder, row in targets]
    if any((RUN / variant).exists() for variant in EXCLUDED):
        raise RuntimeError('Excluded quality results exist; inspect before changing scope')
    SCOPE.mkdir(mode=0o700)
    shutil.copyfile(pipeline.PLAN, SCOPE / 'original-plan.json')
    shutil.copyfile(pipeline.EXECUTION, SCOPE / 'original-execution.json')
    save('benchmark-plan', reduced)
    decision = {'time': time.time(), 'requested_by': 'user', 'maximum_quantization': 'Q5',
                'reason': 'Larger/slower variants cancelled; Q5 only exploratory for future calibrated compression.',
                'retained': list(ALLOWED), 'cancelled': list(EXCLUDED), 'quality_cases_per_variant': 192,
                'quality_cases_total': 768, 'cases_verifier_runtime_api_limits_unchanged': True,
                'original_plan_sha256': pipeline.digest(pipeline.PLAN),
                'original_execution_sha256': pipeline.digest(pipeline.EXECUTION),
                'subset_plan_sha256': pipeline.digest(SCOPE / 'benchmark-plan.json'),
                'scope_controller_sha256': pipeline.digest(Path(__file__)),
                'original_controller_may_refuse_missing_cancelled_weights': True,
                'promotion_allowed': False}
    save('decision', decision)
    mounts = (Path('/'), STAGING)
    receipt = {'time': time.time(), 'status': 'deleting',
               'free_before': {str(p): shutil.disk_usage(p).free for p in mounts}, 'files': []}
    save('retirement', receipt)
    for (path, folder, row), identity in zip(targets, identities):
        if checked_file(path, folder, row['bytes']) != identity or opened_targets([path]):
            raise RuntimeError('Deletion target changed or opened: ' + str(path))
        path.unlink()
        receipt['files'].append({**identity, 'deleted': not path.exists(),
                                 'sha256_from_prior_verified_plan': row['sha256']})
        save('retirement', receipt)
    receipt.update(status='complete', deleted_bytes=sum(r['bytes'] for r in receipt['files']),
                   free_after={str(p): shutil.disk_usage(p).free for p in mounts})
    save('retirement', receipt)
    print(json.dumps(receipt), flush=True)


def check_scope():
    decision = json.loads((SCOPE / 'decision.json').read_text())
    original = json.loads(pipeline.PLAN.read_text())
    reduced = json.loads((SCOPE / 'benchmark-plan.json').read_text())
    if reduced != subset(original):
        raise RuntimeError('Scope altered more than the model subset')
    for path, key in ((pipeline.PLAN, 'original_plan_sha256'), (pipeline.EXECUTION, 'original_execution_sha256'),
                      (SCOPE / 'benchmark-plan.json', 'subset_plan_sha256'), (Path(__file__), 'scope_controller_sha256')):
        if pipeline.digest(path) != decision[key]:
            raise RuntimeError('Scope evidence changed: ' + str(path))
    retirement = json.loads((SCOPE / 'retirement.json').read_text())
    if retirement['status'] != 'complete' or any(Path(row['path']).exists() for row in retirement['files']):
        raise RuntimeError('Cancelled weights were not completely removed')
    pipeline.verify_inputs(original)
    return reduced, decision


def completed_variants():
    return [variant for variant in ALLOWED if (RUN / ('completed-' + variant + '.json')).exists()]


def verify_completions(plan):
    cases = {row['id']: row for row in json.loads((RUN / 'cases.json').read_text())}
    for model in plan['models']:
        variant = model['variant']
        marker = json.loads((RUN / ('completed-' + variant + '.json')).read_text())
        if marker['n'] != len(cases) or marker['raw_sha256'] != pipeline.digest(RUN / variant / 'results.jsonl'):
            raise RuntimeError('Completion evidence differs: ' + variant)
        rows = regrade(RUN, variant, cases)
        if set(rows) != set(cases) or any('ConnectError' in r.get('exception', '') for r in rows.values()):
            raise RuntimeError('Incomplete or invalid quality run: ' + variant)


def supervise():
    with (SCOPE / 'supervisor.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            plan, decision = check_scope()
            save('progress', {'phase': 'waiting_for_four_complete_variants', 'time': time.time(), 'completed': completed_variants()})
            previous = []
            while len(completed_variants()) != len(ALLOWED):
                current = completed_variants()
                if current != previous:
                    save('progress', {'phase': 'waiting_for_four_complete_variants', 'time': time.time(), 'completed': current})
                    previous = current
                if not lab.active(lab.name('pipeline')):
                    raise RuntimeError('Original controller stopped before the approved subset completed')
                pipeline.require_hold()
                time.sleep(2)
            verify_completions(plan)
            # All approved cases finished. Retire the old seven-variant orchestrator, never an in-flight case.
            if lab.active(lab.name('eval')):
                raise RuntimeError('An evaluation is still active after all completion markers')
            lab.stop(lab.name('pipeline'))
            pipeline.finish()
            plan, decision = check_scope()
            error_path = RUN / 'screen-error.json'
            if error_path.exists() and 'Missing or incomplete model' not in json.loads(error_path.read_text()).get('traceback', ''):
                raise RuntimeError('Unexpected legacy controller failure; inspect preserved traceback')
            if any(lab.active(unit) for unit in (*lab.LAB_UNITS, lab.name('guard'))) or pipeline.PROTECTION.exists():
                raise RuntimeError('Laboratory cleanup incomplete')
            result = analyze(RUN, plan)
            result['scope_amendment'] = decision
            result['excluded_variants_are_user_cancelled_not_failures'] = list(EXCLUDED)
            save('comparison', result)
            save('complete', {'time': time.time(), 'variants': list(ALLOWED), 'n': 768,
                              'production_stays_off': True, 'temporary_protection_removed': True,
                              'legacy_error_preserved_if_present': error_path.exists(),
                              'comparison_sha256': pipeline.digest(SCOPE / 'comparison.json')})
            save('progress', {'phase': 'four_variant_comparison_complete_production_held_off', 'time': time.time()})
        except BaseException:
            save('error', {'time': time.time(), 'traceback': traceback.format_exc()})
            raise


def launch():
    check_scope()
    if lab.active(UNIT):
        raise RuntimeError('Scope supervisor already active')
    subprocess.run(['systemd-run', '--collect', '--unit=' + UNIT, '--property=MemoryMax=512M',
                    '--property=RuntimeMaxSec=115200', '--property=WorkingDirectory=' + str(ROOT),
                    '--property=Environment=PYTHONPATH=' + str(ROOT) + ':' + str(lab.API),
                    '--property=StandardOutput=append:' + str(SCOPE / 'supervisor.log'),
                    '--property=StandardError=append:' + str(SCOPE / 'supervisor.log'),
                    lab.PYTHON, str(Path(__file__).resolve()), 'supervise'], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'launch', 'supervise'))
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError('Dedicated server root required')
    lab.configure(RUN, 'paperagent-qseries')
    globals()[args.action]()
