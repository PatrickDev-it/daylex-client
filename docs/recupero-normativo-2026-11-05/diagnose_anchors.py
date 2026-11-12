import json,sqlite3
from pathlib import Path
from collections import Counter
from paperagent_server.legal.library import Library
from paperagent_server.legal import topics
from evals.retrieval_baseline import FIXTURES,ranking_metrics
r=Path('/srv/paperagent/experiments/retrieval-20261105')
lib=Library('/opt/paperagent/legal/legal.sqlite')
gold={c['id']:c for c in json.loads((FIXTURES/'gold_cases.json').read_text())['cases']}
rows=json.loads((r/'results/passages.json').read_text())['rows']
out=[]
for row in rows:
    q=gold[row['id']]['question']
    anchors=list(dict.fromkeys([(c.act,c.num) for c in lib.citations(q)]+[a for m in topics.matched(q) for a in m]))
    anchors=[a for a in anchors if lib.article(*a)]
    found=list(dict.fromkeys(anchors+[tuple(a) for a in row['modes']['dense']['found']]))
    out.append({'id':row['id'],'query':q,'anchors':anchors,'score':ranking_metrics({tuple(a) for a in row['expected']},found,20),'found':found[:20]})
print(json.dumps({'n':len(out),'recall20':sum(x['score']['recall'] for x in out)/len(out),'misses':[x for x in out if x['score']['recall']<1]},ensure_ascii=False))
(r/'results/anchors-diagnostic.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
db=sqlite3.connect(r/'history/jobs.sqlite'); db.row_factory=sqlite3.Row
for j in db.execute("SELECT * FROM jobs WHERE status='failed'"):
    c=db.execute("SELECT * FROM checkpoints WHERE job=? AND name='article'",(j['id'],)).fetchone()
    if c:
        raw=json.loads((r/'history/objects'/c['sha256']).read_text()); data=raw.get('data') or {}
        ats=[data.get('atto')]+(data.get('lista') or [])
        print(json.dumps({'spec':json.loads(j['spec']),'success':raw.get('success'),'data_keys':list(data),'articles':[{k:a.get(k) for k in ('annoGU','meseGU','giornoGU','numeroGU','articoloDataInizioVigenza','articoloDataFineVigenza')} for a in ats if a]},ensure_ascii=False))
