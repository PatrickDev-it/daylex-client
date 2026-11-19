from pathlib import Path
import json, sqlite3
from evals.legal_domains import AREAS, SECTORS
from paperagent_server.legal.jobs import canonical
ROOT=Path('/srv/paperagent/experiments/retrieval-20261105')
PAIRS=[('c.c.','1321','1325'),('c.p.c.','474','480'),('c.c.','2043','2051'),('c.c.','337ter','404'),('c.c.','456','565'),('c.c.','832','1117'),('c.c.','1571','1594'),('c.c.','2094','2119'),('Cost.','38','36'),('c.c.','2325','2475'),('CCII','2','3'),('D.Lgs. 385/1993','117','119'),('D.Lgs. 58/1998','21','23'),('cod. ass.','188','190'),('D.P.R. 600/1973','32','42'),('L. 241/1990','2','7'),('cod. contratti pubblici','1','94'),('D.P.R. 380/2001','6','10'),('cod. ambiente','3ter','192'),('c.p.','43','56'),('D.Lgs. 231/2001','5','6'),('cod. privacy','13','23'),('c.p.i.','1','20'),('L. 287/1990','2','3'),('cod. consumo','33','52'),('L. 24/2017','1','7'),('D.Lgs. 286/1998','5','19'),('L. 218/1995','3','57'),('cod. nav.','1','400'),('L. 203/1982','1','4'),('cod. terzo settore','4','5'),('c.p.c.','163','183')]
DATES=('2020-01-01','2023-07-01','2026-11-05')
with sqlite3.connect('file:/opt/paperagent/legal/legal.sqlite?mode=ro',uri=True) as db:
 rows={r[0]:r[1] for r in db.execute('SELECT key,urn FROM acts')}
 rows.update({'D.P.R. 600/1973':'urn:nir:stato:decreto.del.presidente.della.repubblica:1973-09-29;600','L. 287/1990':'urn:nir:stato:legge:1990-10-10;287','L. 24/2017':'urn:nir:stato:legge:2017-03-08;24','L. 218/1995':'urn:nir:stato:legge:1995-05-31;218','L. 203/1982':'urn:nir:stato:legge:1982-05-03;203'})
 for key,annex in [('c.c.',2),('c.p.c.',1),('c.p.',1),('cod. nav.',1)]: rows[key]+=':'+str(annex)
 plans=[]; gaps=[]
 for i,((area,_,_), (act,*nums)) in enumerate(zip(AREAS,PAIRS,strict=True)):
  urn=rows.get(act,'')
  if not urn.startswith('urn:nir:'):
   gaps.append({'area':area,'act':act,'reason':'national_source_not_in_snapshot','urn':urn});continue
  for n in nums:
   for day in DATES:
    spec={'mode':'article','parser':1,'key':act,'urn':urn,'num':n,'as_of':day}
    if act=='cod. contratti pubblici':spec['published_on']='2023-03-31'
    plans.append({'source':'normattiva-api','spec':spec})
 coverage={'schema':1,'scope':'Due articoli per area, tre date; campione iniziale non copertura universale','dates':DATES,'domains':[{'area':a[0],'sector':SECTORS[i%len(SECTORS)][0],'act':p[0],'articles':p[1:]} for i,(a,p) in enumerate(zip(AREAS,PAIRS,strict=True))],'gaps':gaps}
 for name,value in [('history-plan.json',plans),('history-coverage-plan.json',coverage)]:
  target=ROOT/name
  if target.exists() and target.read_bytes()!=canonical(value):raise RuntimeError('Frozen plan differs')
  target.write_bytes(canonical(value))
 print(json.dumps({'requests':len(plans),'areas':len(AREAS),'gaps':gaps,'urns':{k:rows.get(k) for k in ['c.c.','c.p.c.','c.p.','Cost.']}}))
