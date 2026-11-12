"""Read-only descriptive statistics; no inference and no changes to frozen outcomes."""
import json
import statistics
import time
from collections import Counter
from pathlib import Path

ROOT = Path('/srv/paperagent/experiments/qseries-20261105')
RUN = ROOT / 'comparativo/screening'
plan_path = ROOT / 'scope-q5/benchmark-plan.json'
if not plan_path.exists():
    plan_path = ROOT / 'comparativo/benchmark-plan.json'
plan = json.loads(plan_path.read_text())
selected_variants = {row['variant'] for row in plan['models']}
cases = json.loads((RUN / 'cases.json').read_text())
target_flows = Counter(c['flow'] for c in cases)
output = {'time': time.time(), 'variants': {}, 'expected_total': len(selected_variants) * len(cases),
          'active_plan': str(plan_path)}
for path in RUN.glob('*/results.jsonl'):
    if path.parent.name not in selected_variants:
        continue
    lines = path.read_text().splitlines(keepends=True)
    rows = [json.loads(line) for line in lines if line.endswith('\n')]
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate IDs')
    flows = {}
    for flow, target in target_flows.items():
        selected = [r for r in rows if r['flow'] == flow]
        flows[flow] = {'n': len(selected), 'target': target,
                       'mean_seconds': statistics.mean(r['seconds'] for r in selected) if selected else None}
    total = sum(r['seconds'] for r in rows)
    flow_estimate = sum(f['target'] * f['mean_seconds'] for f in flows.values()) if all(f['n'] for f in flows.values()) else None
    output['variants'][path.parent.name] = {
        'n': len(rows), 'passed': sum(r['passed'] for r in rows), 'seconds': total,
        'mean_seconds': total / len(rows), 'median_seconds': statistics.median(r['seconds'] for r in rows),
        'exceptions': dict(Counter(r.get('exception', '').split(':')[0] for r in rows if r.get('exception'))),
        'flows': flows, 'projected_suite_seconds_by_flow': flow_estimate,
        'projected_remaining_seconds_by_flow': flow_estimate - total if flow_estimate else None,
        'areas_seen': len({r['area'] for r in rows}), 'sectors_seen': len({r['sector'] for r in rows}),
    }
memory = json.loads((ROOT / 'reports/memory-validation.json').read_text())
variants = {key: row for key, row in memory['variants'].items() if key in selected_variants}
base = variants['original-iq3']
output['pilot_speed_ratios'] = {key: {
    'request_ratio': row['request_seconds'] / base['request_seconds'],
    'decode_ratio': base['timings']['predicted_per_second'] / row['timings']['predicted_per_second'],
    'tokens_per_second': row['timings']['predicted_per_second'],
} for key, row in variants.items()}
if 'original-iq3' in output['variants']:
    base_time = output['variants']['original-iq3']['projected_suite_seconds_by_flow']
    if base_time:
        output['non_guaranteed_projection_hours'] = {
            'same_work_scaled_by_short_pilot_request': base_time * sum(r['request_ratio'] for r in output['pilot_speed_ratios'].values()) / 3600,
            'same_work_scaled_by_short_pilot_decode': base_time * sum(r['decode_ratio'] for r in output['pilot_speed_ratios'].values()) / 3600,
            'limitations': 'Not confidence bounds: short synthetic pilot, few areas, model output lengths and API timeouts can change work substantially.'}
print(json.dumps(output, indent=2))
