import json
from pathlib import Path
from evals.q8_quality import citation_integrity
root = Path('/srv/paperagent/experiments/q8-20261104')
cases = {c['id']: c for c in json.loads((root/'cases.json').read_text())}
report = {}
for variant in ('baseline', 'candidate'):
    rows = [json.loads(line) for line in (root/variant/'results.jsonl').read_text().splitlines()]
    results = [{'id': r['id'], 'recorded': r['checks']['citation_integrity'], 'recomputed': citation_integrity(cases[r['id']], r['reply']['evidence'])} for r in rows if r['flow'] == 'citation']
    assert len(results) == 32 and all(r['recorded'] == r['recomputed'] for r in results)
    report[variant] = {'n': 32, 'verified': sum(r['recomputed'] for r in results), 'all_consistent': True, 'cases': results}
(root/'citation-recheck.json').write_text(json.dumps(report, indent=2))
print(json.dumps({k:{a:b for a,b in v.items() if a!='cases'} for k,v in report.items()}))
