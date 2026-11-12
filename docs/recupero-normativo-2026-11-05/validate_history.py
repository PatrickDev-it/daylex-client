import json,sqlite3,hashlib
from collections import Counter,defaultdict
from pathlib import Path
from paperagent_server.legal.library import Library
from paperagent_server.legal.temporal import resolve
from paperagent_server.legal.verify import verify
R=Path('/srv/paperagent/experiments/retrieval-20261105')
p=Path(json.loads((R/'results/history-generation.json').read_text())['path'])
lib=Library(p); checked=verify(p,p.parent/'raw')
rows=[]
for request in json.loads((R/'history-plan.json').read_text()):
    spec=request['spec']; result=resolve(lib,spec['key'],spec['num'],spec['as_of'])
    rows.append({'act':spec['key'],'num':spec['num'],'as_of':spec['as_of'],'status':result['status'],
                 'evidence':bool(result['evidence'])})
with sqlite3.connect(p) as db:
    temporal={'observations':db.execute('SELECT count(*) FROM legal_versions').fetchone()[0],
              'articles':db.execute('SELECT count(*) FROM (SELECT DISTINCT act,num FROM legal_versions)').fetchone()[0],
              'acts':db.execute('SELECT count(DISTINCT act) FROM legal_versions').fetchone()[0]}
report={'statuses':dict(Counter(r['status'] for r in rows)),'temporal':temporal,'rows':rows,
        'source_manifest_verified':True,'legal_qualification':False,'release_id':checked['release_id'],
        'index_manifest':json.loads((R/'history-index/manifest.json').read_text())}
(R/'results/history-validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({k:report[k] for k in ('statuses','temporal','release_id')},ensure_ascii=False))
