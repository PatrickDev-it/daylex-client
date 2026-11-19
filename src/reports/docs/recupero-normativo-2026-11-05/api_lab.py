from pathlib import Path
import json,sys
R=Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0,str(R/'source-final'))
from deploy import q8_lab as lab
from paperagent_server.config import deploy_env,read_env_file
lab.configure(R,'paperagent-rag')
if lab.active('paperagent-rag-semantic-v3') or lab.active('paperagent-rag-semantic-eval'):
    raise RuntimeError('model evaluation still active')
if not lab.active(lab.name('model')): lab.model(lab.BASELINE,999,1,32768)
env=deploy_env();env.update(read_env_file(R/'token.env'))
env.update(LLM_PORT='8082',API_PORT='8788',RUN_LOG=str(R/'api-runs.jsonl'),
    FASCICOLI_DIR=str(R/'fascicoli'),ACCESS_KEYS=str(R/'keys.tsv'),LEGAL_QUERY_PLANNING='on',
    SEMANTIC_AUDIT_MODE='shadow',PAPERAGENT_RETRIEVAL_URL='http://127.0.0.1:8088',
    LEGAL_DB=json.loads((R/'results/history-generation.json').read_text())['path'])
if env.get('CAPABILITY_LLM_URL'):env['CAPABILITY_LLM_URL']='http://127.0.0.1:8082'
p=R/'api-rfc034.env';p.write_text(''.join(f'{k}={v}\n' for k,v in env.items()));p.chmod(0o600)
lab.unit(lab.name('api'),[lab.PYTHON,'-m','uvicorn','api_diagnostic:app',
    '--host','127.0.0.1','--port','8788','--no-access-log'],memory='8G',props=(
    'EnvironmentFile='+str(p),'WorkingDirectory='+str(R/'source-final'),
    'Requires='+lab.name('guard')+'.service'))
health=lab.wait_health(8788)
(R/'results/api-lab-health.json').write_text(json.dumps(health,indent=2))
print(json.dumps({'ready':True,'query_planning':True,'production_held':True}))
