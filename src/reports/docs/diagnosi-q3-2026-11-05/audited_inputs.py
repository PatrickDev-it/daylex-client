"""Explicit versioned data corrections; V1 results stay immutable, no threshold changes."""
import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source'))
from evals.guided_cases import cases
from paperagent_server.legal.library import Library

CORRECTIONS = {
    'area:trasporti:1': (
        'Quale norma regola la risoluzione del contratto di passaggio marittimo per morte o impedimento '
        'del passeggero prima della partenza, non imputabile a lui?',
        'Il bersaglio art. 400 riguarda impedimento del passeggero, non danni ai bagagli.'),
    'sector:energia:1': (
        'Quale disposizione impone di definire le condizioni della autorizzazione integrata ambientale '
        'avendo a riferimento le conclusioni sulle migliori tecniche disponibili, dette BAT?',
        'Il bersaglio art. 29-bis riguarda le BAT; la domanda V1 era genericamente riferita agli impianti AIA.'),
}
library = Library(json.loads((R / 'results/generation.json').read_text())['path'])
rows, changes = [], []
for case in cases():
    if case['id'] in CORRECTIONS:
        question, reason = CORRECTIONS[case['id']]
        changes.append({'id': case['id'], 'previous': case['question'], 'replacement': question, 'reason': reason})
        case = {**case, 'question': question}
    article = library.article(*case['expected'])
    assert article and article.text
    rows.append({**case, 'source_url': article.url, 'source_text': article.text, 'source_rubrica': article.rubrica})
report = {'version': 2, 'qualification': 'agent_reviewed_development_not_professional_gold',
          'changes': changes, 'cases': rows}
path = R / 'results/audited-inputs-v2.json'
if path.exists():
    raise RuntimeError('immutable corrected input exists')
path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
for row in rows:
    if row['expected'][0] in ('D.P.R. 600/1973', 'L. 287/1990', 'L. 24/2017', 'L. 218/1995', 'L. 203/1982'):
        print(json.dumps({k: row[k] for k in ('id', 'question', 'source_rubrica', 'source_text')}, ensure_ascii=False))
