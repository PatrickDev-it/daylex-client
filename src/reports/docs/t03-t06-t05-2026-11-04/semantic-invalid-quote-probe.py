import asyncio,json
from types import SimpleNamespace
from paperagent_server.semantic_audit import observe
class Scheduler:
 async def structured(self,*args,**kwargs):
  yield {'type':'json','data':{'results':[{'index':0,'label':'entailed','evidence_quote':'citazione inventata'}]}}
run=SimpleNamespace(plan=SimpleNamespace(prompt='',document=None,sources='',passages='Fattura 17: il saldo non risulta pagato.'),state=SimpleNamespace(calls=[]),metrics=SimpleNamespace(semantic_audit=None))
async def check():
 async for _ in observe(Scheduler(),run,'La fattura risulta pagata.'):pass
asyncio.run(check())
print(json.dumps(run.metrics.semantic_audit))
