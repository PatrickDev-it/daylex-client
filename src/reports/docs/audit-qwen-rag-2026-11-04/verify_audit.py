"""Check the audit deliverable and freeze observed verification, without re-running application tests."""
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
report = ROOT / 'docs/AUDIT-QWEN-RAG-CODICE-2026-11-04.txt'
body = report.read_text(encoding='utf-8')
coverage = json.loads((HERE/'coverage.json').read_text(encoding='utf-8'))
probes = json.loads((HERE/'probe-results.json').read_text(encoding='utf-8'))
assert len(probes['results']) == 9
assert all(f'P{i:02}' in body for i in range(1, 10))
assert all(f'C{i:02}' in body for i in range(1, 11))
assert all(f'T{i:02}' in body for i in range(1, 13))
assert all(x['files'] == x['fully_read_files'] for x in coverage['summary'].values())
assert sum(x['lines'] for x in coverage['summary'].values()) == 19767
changes = []
for rows in coverage['groups'].values():
    for row in rows:
        if hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest() != row['sha256']:
            changes.append(row['path'])
assert not changes, changes
known = {Path(r['path']).name for rows in coverage['groups'].values() for r in rows}
refs = sorted(set(re.findall(r'\b([a-z_]+\.py):\d+', body)))
assert all(r in known for r in refs), refs
out = {
    'checked_at': datetime.now(UTC).isoformat(),
    'document_checks': 'PASS',
    'report': {'path': report.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(report.read_bytes()).hexdigest(),
               'lines': len(body.splitlines()), 'words': len(body.split())},
    'source_coverage': coverage['summary'],
    'source_hashes_unchanged': True,
    'counterexamples': {'command': 'python docs/audit-qwen-rag-2026-11-04/probes.py',
                        'observed_limitations_reproduced': len(probes['results']),
                        'results': 'probe-results.json', 'network': False, 'production': False},
    'existing_suite_observed_earlier_in_this_audit': {
        'cwd': 'paper_agent_server', 'command': 'python -m pytest -q', 'exit_code': 0,
        'result': '528 passed, 1 warning in 7.66s', 'warning': 'Starlette/httpx deprecation',
        'not_rerun_by_this_script': True},
    'limits': ['No live Qwen/GPU/Flutter/production tests in this audit.',
               'Nine probes pin current limitations and are not desired correctness expectations.',
               'Reading every backend line is not exhaustive path execution or legal certification.',
               'Client/deploy/eval selection is explicit, not an audit of all project files.']
}
(HERE/'verification.json').write_text(json.dumps(out, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
print(json.dumps({'document_checks': 'PASS', 'source_hashes_unchanged': True,
                  'files': sum(x['files'] for x in coverage['summary'].values()),
                  'lines': 19767, 'counterexamples': len(probes['results'])}, indent=2))

