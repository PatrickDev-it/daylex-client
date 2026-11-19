import json,sqlite3,hashlib
from pathlib import Path
from collections import Counter
from paperagent_server.legal.library import Library
from paperagent_server.legal.temporal import resolve
R=Path('/srv/paperagent/experiments/retrieval-20261105')
p=Path(json.loads((R/'results/history-generation.json').read_text())['path'])
lib=Library(p)
coverage=json.loads((R/'history-coverage-plan.json').read_text())
rows=json.loads((R/'results/history-validation.json').read_text())['rows']
per_area={};per_sector={}
for domain in coverage['domains']:
    selected=[r for r in rows if r['act']==domain['act'] and r['num'] in domain['articles']]
    per_area[domain['area']]=dict(Counter(r['status'] for r in selected))
    per_sector.setdefault(domain['sector'],Counter()).update(r['status'] for r in selected)
checks=[]
for domain in coverage['domains']:
    for day in ('1800-01-01','2030-01-01'):
        status=resolve(lib,domain['act'],domain['articles'][0],day)
        checks.append({'area':domain['area'],'date':day,'status':status['status'],'no_evidence':status['evidence'] is None})
with sqlite3.connect('file:/opt/paperagent/legal/legal.sqlite?mode=ro',uri=True) as old, sqlite3.connect(p) as new:
    unchanged={}
    for table in ('acts','articles','rulings','gaps'):
        before=sorted(old.execute('SELECT * FROM '+table).fetchall(),key=repr)
        after=sorted(new.execute('SELECT * FROM '+table).fetchall(),key=repr)
        unchanged[table]=before==after
    prior={r[0] for r in old.execute('SELECT id FROM legal_versions')}
    after={r[0] for r in new.execute('SELECT id FROM legal_versions')}
    unchanged['old_temporal_preserved']=prior<=after
report={'per_area':per_area,'per_sector':{k:dict(v) for k,v in per_sector.items()},'boundary_checks':checks,
        'immutable_base_tables':unchanged,'equal_request_counts':all(sum(v.values())==6 for v in per_area.values())
            and all(sum(v.values())==12 for v in per_sector.values()),'universal_coverage':None,
        'sector_assignment':'administrative quota pairing only; not proof of sector-specific legal adequacy'}
assert all(unchanged.values()) and all(r['no_evidence'] for r in checks) and report['equal_request_counts']
(R/'results/history-parity.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({'areas':len(per_area),'sectors':len(per_sector),'boundary_checks':len(checks),'checks_passed':True}))
