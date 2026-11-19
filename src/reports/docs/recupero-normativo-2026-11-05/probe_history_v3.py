from pathlib import Path
import json
from paperagent_server.legal.jobs import Jobs
from paperagent_server.legal.acquisition import request
from paperagent_server.legal.registry import NORMATTIVA_API
root=Path('/srv/paperagent/experiments/retrieval-20261105')
j=Jobs(root/'history-probe')
try:
 with j.writer():
  for act,urn,num in [('Cost.','urn:nir:stato:costituzione:1947-12-27','38'),('c.c.1','urn:nir:stato:regio.decreto:1942-03-16;262:1','1321'),('c.c.2','urn:nir:stato:regio.decreto:1942-03-16;262:2','1321'),('c.p.c.1','urn:nir:stato:regio.decreto:1940-10-28;1443:1','163')]:
   spec={'mode':'article','parser':1,'key':act,'urn':urn,'num':num,'as_of':'2020-01-01'}
   key=j.enqueue('normattiva-api',spec)
   try:
    body,meta=request(j,key,'normattiva-api','article',NORMATTIVA_API+'/atto/dettaglio-atto-urn',payload={'urn':urn+'~art'+num+'!vig=2020-01-01'})
   except ValueError as exc:
    print(json.dumps({'act':act,'error':str(exc)}),flush=True);continue
   data=json.loads(body);a=(data.get('data')or{}).get('atto')or{}
   print(json.dumps({'act':act,'success':data.get('success'),'keys':list(a),'identity':{k:a.get(k) for k in ['annoProvvedimento','meseProvvedimento','giornoProvvedimento','numeroProvvedimento','articoloDataInizioVigenza','articoloDataFineVigenza']},'metadata':{k:v for k,v in a.items() if k!='articoloHtml'},'html_start':a.get('articoloHtml','')[:700],'list_count':len((data.get('data')or{}).get('lista')or[])}),flush=True)
finally:j.close()
