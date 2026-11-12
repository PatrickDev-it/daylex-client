"""Separate source-grounded locator holdout. No outcome-guided edits or model-written labels."""
import hashlib
import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from evals.legal_domains import DOMAINS
from paperagent_server.legal.library import Library

AREA = [
 ('c.c.', '1326', '1372'), ('c.p.c.', '633', '615'), ('c.c.', '2049', '2054'), ('c.c.', '143', '315bis'),
 ('c.c.', '467', '536'), ('c.c.', '1102', '1123'), ('c.c.', '1575', '1590'), ('c.c.', '2103', '2118'),
 ('c.c.', '2114', '2116'), ('c.c.', '2380bis', '2476'), ('CCII', '40', '121'), ('D.Lgs. 385/1993', '118', '120'),
 ('D.Lgs. 58/1998', '24', '25'), ('cod. ass.', '144', '148'), ('D.P.R. 600/1973', '38', '39'),
 ('L. 241/1990', '21octies', '22'), ('cod. contratti pubblici', '17', '50'), ('D.P.R. 380/2001', '9bis', '36bis'),
 ('cod. ambiente', '193', '208'), ('c.p.', '40', '42'), ('D.Lgs. 231/2001', '7', '25'), ('GDPR', '15', '17'),
 ('c.p.i.', '22', '45'), ('L. 287/1990', '4', '15'), ('cod. consumo', '36', '59'), ('L. 24/2017', '5', '9'),
 ('D.Lgs. 286/1998', '4', '22'), ('L. 218/1995', '16', '64'), ('cod. nav.', '408', '412'),
 ('L. 203/1982', '5', '45'), ('cod. terzo settore', '6', '7'), ('c.p.c.', '171ter', '281decies'),
]
SECTOR = [
 ('D.Lgs. 81/2008', '26', '37'), ('D.Lgs. 81/2008', '89', '96'), ('c.c.', '1470', '1759'),
 ('c.c.', '1476', '1511'), ('CAD', '21', '23'), ('GDPR', '86', '17'), ('cod. ambiente', '268', '270'),
 ('L. 203/1982', '27', '41'), ('c.c.', '1696', '1698'), ('c.c.', '1784', '1785'), ('L. 24/2017', '6', '10'),
 ('D.Lgs. 58/1998', '22', '30'), ('D.Lgs. 33/2013', '3', '14'), ('cod. terzo settore', '13', '22'),
 ('c.c.', '2', '10'), ('L. 218/1995', '58', '62'),
]
library = Library(json.loads((R / 'results/generation.json').read_text())['path'])
old = json.loads((R / 'results/audited-inputs-v2.json').read_text())['cases']
previous = {tuple(c['expected']) for c in old}
rows, gaps = [], []
for domain, (act, *nums) in zip(DOMAINS, AREA + SECTOR, strict=True):
    for index, num in enumerate(nums):
        article = library.article(act, num)
        key = f'{domain.axis}:{domain.key}:{index}'
        if article is None or (act, num) in previous:
            gaps.append({'id': key, 'target': [act, num], 'reason': 'absent_or_used'})
            continue
        body = ' '.join(article.text.split())
        # A source fragment locator test, not a question requiring an unsupplied legal opinion.
        fragment = body[:320].rsplit(' ', 1)[0]
        question = f'Nel contesto {domain.label}, trova la disposizione che contiene questo estratto: «{fragment}».'
        rows.append({'id': key, 'axis': domain.axis, 'domain': domain.key, 'question': question,
                     'expected': [act, num], 'source_url': article.url,
                     'source_sha256': hashlib.sha256(article.text.encode()).hexdigest(),
                     'source_rubrica': article.rubrica, 'source_text': article.text})
report = {'method': 'source_fragment_locator_holdout_not_semantic_legal_qualification',
          'cases': rows, 'gaps': gaps, 'legal_qualification': False,
          'note': 'Equal domain counts; same statutes, different articles from the authored 96. Some targets may occur in legacy external regressions.'}
path = R / 'results/blind-inputs.json'
if path.exists():
    raise RuntimeError('immutable holdout exists')
path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps({'n': len(rows), 'gaps': gaps, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))
assert len(rows) == 96 and not gaps
