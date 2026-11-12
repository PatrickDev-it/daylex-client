import sys,json,time,pathlib,statistics,os
sys.path.insert(0,'/opt/paperagent/retrieval/src')
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.retrieval import LocalBackend
from evals.retrieval_baseline import FIXTURES
from evals.multiarea_benchmark import quantiles
out=pathlib.Path('/opt/paperagent/benchmarks/consolidation-20261104');before=json.loads((out/'hybrid.json').read_text());cases={c['id']:c for c in json.loads((FIXTURES/'gold_cases.json').read_text())['cases']}
provider=LegalProvider(Library('/opt/paperagent/legal/legal.sqlite'),backend=LocalBackend('http://127.0.0.1:8086'));rows=[]
for row in before['rows']:
 start=time.perf_counter();result=provider.retrieve(cases[row['id']]['question'],limit=40,mode='dense');ms=(time.perf_counter()-start)*1000
 found=[[r.locator['act'],r.locator['num']] for r in result.items]
 rows.append({'id':row['id'],'identical_ranking':found==row['modes']['dense']['found'],'ms':ms,'degraded':result.degraded})
report={'mode':'dense','rows':rows,'identical_rankings':sum(r['identical_ranking'] for r in rows),'degraded':sum(bool(r['degraded']) for r in rows),'latency':quantiles([r['ms'] for r in rows])}
(out/'profile-optimized.json').write_text(json.dumps(report,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='rows'}))
