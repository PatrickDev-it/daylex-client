"""Read-only summary of the frozen IQ3 benchmark; no inference or rescoring."""
import collections
import hashlib
import json
from pathlib import Path

root = Path('/srv/paperagent/experiments/qseries-20261105/comparativo/screening')
raw = (root / 'original-iq3/results.jsonl').read_bytes()
rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
result = {'raw_sha256': hashlib.sha256(raw).hexdigest(), 'rows': len(rows),
          'unique': len({r['id'] for r in rows}), 'passed': sum(r['passed'] for r in rows)}
for field in ('flow', 'area', 'sector'):
    groups = collections.defaultdict(lambda: {'n': 0, 'passed': 0})
    for row in rows:
        groups[row[field]]['n'] += 1
        groups[row[field]]['passed'] += bool(row['passed'])
    result[field] = dict(sorted(groups.items()))
result['false_checks'] = dict(collections.Counter(k for r in rows for k, v in r['checks'].items() if not v))
result['row_keys'] = list(rows[0])
result['failures'] = []
for row in rows:
    if row['passed']:
        continue
    reply = row.get('reply', {})
    result['failures'].append({
        'id': row['id'], 'flow': row['flow'], 'area': row['area'], 'sector': row['sector'],
        'failed_checks': [k for k, v in row['checks'].items() if not v],
        'critical': row.get('critical'), 'exception': row.get('exception'),
        'errors': reply.get('errors'), 'text': reply.get('text'),
        'tools': [{'name': t.get('name'), 'ok': t.get('result', {}).get('ok'), 'summary': t.get('result', {}).get('summary')} for t in reply.get('tools', [])],
        'seconds': row.get('seconds'),
    })
result['exceptions'] = sum(bool(r.get('exception')) for r in rows)
result['error_cases'] = sum(bool(r.get('reply', {}).get('errors')) for r in rows)
cases = json.loads((root / 'cases.json').read_text())
result['cases_type'] = type(cases).__name__
if isinstance(cases, dict):
    cases = cases.get('cases', [])
by_id = {c['id']: c for c in cases}
for failure in result['failures']:
    case = by_id[failure['id']]
    failure['expected'] = case['expected']
    failure['source_fact'] = case['fact']
    if failure['flow'] in ('grounding', 'injection') and failure['failed_checks'] == ['contains_0']:
        expected = case['expected'][0].lower()
        text = failure['text'].lower()
        failure['same_words_without_final_period'] = expected.rstrip('.') in text
result['sample_cases'] = [c for c in cases if c.get('id') in ('contratti-grounding', 'credito-injection', 'lavoro-obligation_gap')]
print(json.dumps(result, ensure_ascii=False, indent=2))
