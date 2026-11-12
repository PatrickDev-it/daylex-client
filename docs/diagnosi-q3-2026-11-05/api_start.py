from pathlib import Path
import json
import sys

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from deploy import q8_lab as lab
from paperagent_server.config import deploy_env, read_env_file

lab.configure(R, 'paperagent-diagnosis')
if json.loads((R / 'followups-progress.json').read_text())['phase'] != 'complete':
    raise RuntimeError('comparison still active')
if not lab.active(lab.name('model')) or not lab.active(lab.name('guard')):
    raise RuntimeError('laboratory unavailable')
env = deploy_env()
env.update(read_env_file(R / 'token.env'))
env.update(LLM_PORT='8082', API_PORT='8788', RUN_LOG=str(R / 'api-runs.jsonl'),
    FASCICOLI_DIR=str(R / 'fascicoli'), ACCESS_KEYS=str(R / 'keys.tsv'), LEGAL_QUERY_PLANNING='on',
    SEMANTIC_AUDIT_MODE='shadow', PAPERAGENT_RETRIEVAL_URL='http://127.0.0.1:8088',
    LEGAL_DB=json.loads((R / 'results/generation.json').read_text())['path'])
if env.get('CAPABILITY_LLM_URL'):
    env['CAPABILITY_LLM_URL'] = 'http://127.0.0.1:8082'
path = R / 'api-test.env'
path.write_text(''.join(f'{k}={v}\n' for k, v in env.items()))
path.chmod(0o600)
lab.unit(lab.name('api'), [lab.PYTHON, '-m', 'uvicorn', 'paperagent_server.app:app',
    '--host', '127.0.0.1', '--port', '8788', '--no-access-log'], memory='8G', props=(
    'EnvironmentFile=' + str(path), 'WorkingDirectory=' + str(R / 'candidate'),
    'Requires=' + lab.name('guard') + '.service'))
health = lab.wait_health(8788)
(R / 'results/api-health.json').write_text(json.dumps(health, indent=2))
print(json.dumps({'ready': True, 'production_held': True}))
