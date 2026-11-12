import json,sys
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0,str(R/'source-final'))
from paperagent_server.legal import query_plan
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.legal.router import article_head
from paperagent_server.retrieval import LocalBackend
from evals.retrieval_baseline import FIXTURES
lib=Library(Path(json.loads((R/'results/history-generation.json').read_text())['path']))
p=LegalProvider(lib,backend=LocalBackend('http://127.0.0.1:8088'))
questions={c['id']:c['question'] for c in json.loads((FIXTURES/'gold_cases.json').read_text())['cases']}
plans={c['id']:c['plan'] for c in json.loads((R/'results/planned.json').read_text())['rows']}
for row in json.loads((R/'results/rendered-evidence-final.json').read_text())['rows']:
 if row['retrieved_recall']>row['shown_recall']:
  result,_=query_plan.retrieve(p,questions[row['id']],plans[row['id']],limit=20)
  text=query_plan.render(p,result)
  for act,num in row['expected']:
   article=lib.article(act,num)
   header=article_head(article,dated=True) if article else ''
   print(json.dumps({'id':row['id'],'reference':[act,num],'header':header,'header_present':header in text,
      'rendered_chars':len(text),'article_available':bool(article)},ensure_ascii=False))
