import json
import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source'))
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.retrieval import LocalBackend
library = Library(json.loads((R / 'results/generation.json').read_text())['path'])
provider = LegalProvider(library, backend=LocalBackend('http://127.0.0.1:8088'))
rows = [json.loads(line) for line in (R / 'results/guided-rows.jsonl').read_text().splitlines()]
for row in rows:
    if row['id'] != 'area:locazioni:0':
        continue
    for question in (row['question'], *row['plan']['queries']):
        for mode in ('dense', 'bm25', 'rrf'):
            result = provider.retrieve(question, mode=mode, limit=40)
            ranks = [(i + 1, c.id) for i, c in enumerate(result.items) if c.locator['act'] == 'c.c.' and c.locator['num'] == '1571']
            print(json.dumps({'query': question, 'mode': mode, 'target': ranks,
                              'first': [c.id for c in result.items[:5]]}, ensure_ascii=False))
