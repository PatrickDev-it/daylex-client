from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.retrieval import LocalBackend
from dataclasses import replace
import json
p=LegalProvider(Library('/opt/paperagent/legal/legal.sqlite'),backend=LocalBackend('http://127.0.0.1:8087'))
cases=json.load(open('evals/fixtures/caucus-v2.3/gold_cases.json'))['cases']
for c in cases:
 r=p.retrieve(c['question'],mode='dense',limit=40)
 if not r.degraded:continue
 print(c['id'],r.degraded)
 data=p.backend.call('search',{'query':c['question'],'release_id':p.release_id,'limit':40})
 for row in data['items']:
  item=p._candidate(row['act'],row['num'],{'dense':float(row['score'])})
  try:
   if item is None:raise ValueError('none')
   if item.version !=row['version']:raise ValueError('version')
   replace(item,passages=((row['start'],row['end']),))
  except Exception as e:print(row, 'length',len(item.text)if item else None,'error',str(e))
 break
