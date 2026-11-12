"""Replay pure API validators on archived public/synthetic results; no inference."""
import hashlib
import inspect
import json
import pathlib
import sys

sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server.checks import finish_note, text_of
from paperagent_server.critique import claim_problems

root = pathlib.Path('/srv/paperagent/experiments/q8-20261104')
cases = {r['id']: r for r in json.loads((root / 'cases.json').read_text())}
rows = [json.loads(line) for line in (root / 'candidate/results.jsonl').read_text().splitlines()]
out = []
for row in rows:
    if row.get('checks', {}).get('executed_mutation') is not False or row['reply']['tools']:
        continue
    before = row['before']
    case = cases[row['id']]
    out.append({'id': row['id'], 'initial_document_present': before is not None,
                'claim_problems': claim_problems(row['reply']['text'], [], before is not None, text_of(before)),
                'finish_note': finish_note(case['prompt'], before, [])})
control = claim_problems('Ho corretto il documento.', [], True, '')
assert 'no_edit' in control
sources = [pathlib.Path(inspect.getfile(function)) for function in (claim_problems, finish_note)]
print(json.dumps({'mode': 'pure_functions_no_inference', 'rows': out, 'positive_control': control,
                  'source_hashes': {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}},
                 ensure_ascii=False))
