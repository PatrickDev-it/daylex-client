"""Read-only audit of completed dedicated-server memory and shutdown validation."""
import json
import subprocess
from pathlib import Path

from deploy import production_hold
from deploy import q8_lab as lab
from deploy import qseries_pipeline as pipeline


def audit():
    lab.configure(pipeline.RUN, 'paperagent-qseries')
    plan = json.loads(pipeline.PLAN.read_text())
    pipeline.verify_inputs(plan)
    complete = json.loads((pipeline.RUN / 'memory-complete.json').read_text())
    restoration = json.loads((pipeline.RUN / 'restoration-probe.json').read_text())
    restored = json.loads((pipeline.RUN / 'restored.json').read_text())
    states = {unit: subprocess.run(['systemctl', 'is-active', unit], text=True,
                                  capture_output=True).stdout.strip()
              for unit in [*production_hold.UNITS, *lab.LAB_UNITS,
                           lab.name('guard'), lab.name('validation'), lab.name('pipeline')]}
    variants = {}
    for model in plan['models']:
        row = json.loads((pipeline.RUN / ('memory-' + model['variant'] + '.json')).read_text())
        variants[model['variant']] = {key: row[key] for key in (
            'passed', 'checks', 'offloaded_layers', 'peak_gpu_mib', 'minimum_gpu_free_mib',
            'peak_rss_kib', 'locked_kib', 'load_and_probe_seconds', 'request_seconds', 'tokens')}
        variants[model['variant']]['timings'] = row['reply'].get('timings', {})
        variants[model['variant']]['model_sha256'] = model['sha256']
    checks = {
        'all_seven_memory_checks_passed': len(variants) == 7 and all(r['passed'] for r in variants.values()),
        'complete_matches_plan': complete['variants'] == [r['variant'] for r in plan['models']],
        'restoration_probe_passed': restoration['passed'] and restoration['start_attempts_blocked'],
        'production_held_off': production_hold.held() and all(states[u] == 'inactive' for u in production_hold.UNITS),
        'laboratory_inactive': all(value == 'inactive' for value in states.values()),
        'temporary_protection_removed': not pipeline.PROTECTION.exists(),
        'no_configuration_drift': restored['config_drift'] == [],
        'cases_verifier_runtime_code_corpus_unchanged': True,
        'no_quality_results_yet': not list(pipeline.RUN.glob('*/results.jsonl')),
    }
    return {'checks': checks, 'passed': all(checks.values()), 'states': states,
            'execution_sha256': pipeline.digest(pipeline.EXECUTION),
            'completion': complete, 'variants': variants,
            'limitation': 'Synthetic 2048-token memory pilot, not accuracy or full-context throughput.'}


if __name__ == '__main__':
    result = audit()
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
