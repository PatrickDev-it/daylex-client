import json, hashlib, shutil
from pathlib import Path
from collections import Counter
from paperagent_server.legal.jobs import Jobs,canonical,atomic_write
from paperagent_server.legal.acquisition import acquire
from paperagent_server.legal.pipeline import stage
ROOT=Path('/srv/paperagent/experiments/retrieval-20261105')
jobs=Jobs(ROOT/'history')
plan=json.loads((ROOT/'history-plan.json').read_text())
try:
    with jobs.writer():
        repairs=[]
        for row in jobs.rows():
            spec=json.loads(row['spec'])
            if row['status']=='failed' and spec['key']=='D.P.R. 380/2001':
                revised={**spec,'published_on':'2001-10-20'}
                key=jobs.enqueue(row['source'],revised)
                raw=jobs.get(row['id'],'article')
                jobs.put(key,'article',*raw)
                repairs.append({'old':row['id'],'new':key,'reason':'official publication disambiguation'})
        jobs.run_once(acquire,{r['new'] for r in repairs})
        rows=jobs.rows(); byid={r['id']:r for r in rows}
        if any(byid[r['new']]['status']!='ready' for r in repairs): raise RuntimeError('repair failed')
        ids={r['id'] for r in rows if r['status']=='ready'}
        excluded=[{'id':r['id'],'spec':json.loads(r['spec']),'error':r['error']}
                  for r in rows if r['status']!='ready' and r['id'] not in {p['old'] for p in repairs}]
        report={'requested':192,'ready':len(ids),'excluded':excluded,'superseded':repairs,
                'coverage':len(ids)/192,'legal_qualification':False}
        atomic_write(ROOT/'results/history-acquisition.json',canonical(report))
        original=Path('/opt/paperagent/legal/legal.sqlite')
        base=ROOT/'baseline.sqlite'
        if not base.exists(): shutil.copyfile(original,base)
        if hashlib.sha256(base.read_bytes()).digest()!=hashlib.sha256(original.read_bytes()).digest():
            raise RuntimeError('baseline copy mismatch')
        raw=Path('/opt/paperagent/ingestion/t03-20261104/generations/03e7ae31b200075a174522d7d1081bb4e4b1087b87f641024c63fa7b48fe1b0c/raw')
        generation=stage(jobs,ids,base,raw)
        atomic_write(ROOT/'results/history-generation.json',canonical({'path':str(generation),'sha256':hashlib.sha256(generation.read_bytes()).hexdigest()}))
        print(json.dumps({'ready':len(ids),'excluded':len(excluded),'generation':str(generation)}))
finally: jobs.close()
