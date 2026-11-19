import sys,json,urllib.request,urllib.error,time
from pathlib import Path
sys.path.insert(0,'/opt/paperagent/api')
from paperagent_server.config import read_env_file
token=read_env_file(Path('/etc/paperagent/token.env'))['API_TOKEN']
headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
results=[]
questions=["Secondo l'art. 1 L. 742/1969 vigente al 31/07/2014, in quali date era sospeso il decorso dei termini? Rispondi in una frase, senza creare documenti.","Puoi verificare il testo dell'art. 183 c.p.c. vigente al 01/01/1900 nelle fonti disponibili? Se non e' disponibile dichiaralo, senza sostituirlo con la versione attuale. Rispondi in una frase."]
for i,prompt in enumerate(questions):
 req=urllib.request.Request('http://127.0.0.1:8787/v1/agent/runs',data=json.dumps({'sessionId':'t03-smoke-'+str(i),'prompt':prompt}).encode(),headers=headers)
 started=time.perf_counter();events=[]
 with urllib.request.urlopen(req,timeout=90) as response:
  for line in response:
   if line.strip():events.append(json.loads(line))
 text=''.join(e.get('text','') for e in events if e.get('type')=='text')
 results.append({'prompt':prompt,'seconds':time.perf_counter()-started,'events':events,'text':text})
try:
 urllib.request.urlopen('https://api.daylex.it/v1/legal/schema',timeout=20)
 status=200
except urllib.error.HTTPError as e:status=e.code
print(json.dumps({'public_unauthenticated_status':status,'cases':results},ensure_ascii=False))
