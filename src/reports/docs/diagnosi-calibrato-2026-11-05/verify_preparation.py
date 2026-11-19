"""Read-only placement and production verification; never starts model inference."""
import datetime
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path('/srv/paperagent/experiments/qseries-20261105')
API = pathlib.Path('/opt/paperagent/api')
sys.path.insert(0, str(API))
from paperagent_server.config import deploy_env
from paperagent_server.protocol import PROTOCOL_HEADER, PROTOCOL_VERSION


def read_json(path):
    return json.loads(path.read_text()) if path.exists() else None


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def device(path):
    return subprocess.check_output(['findmnt', '-n', '-o', 'SOURCE', '--target', str(path)], text=True).strip()


plan = read_json(ROOT / 'comparativo/benchmark-plan.json')
state = read_json(ROOT / 'placement-progress.json')
placement_done = bool(state and state.get('phase') == 'complete')
models = []
if placement_done:
    for row in plan['models']:
        path = pathlib.Path(row['path'])
        actual = sha(path)
        models.append({'variant': row['variant'], 'path': str(path), 'device': device(path),
                       'bytes': path.stat().st_size, 'sha256': actual,
                       'verified': actual == row['sha256'] and path.stat().st_size == row['bytes']})
services = {}
for name in ('paperagent-api', 'paperagent-llm', 'paperagent-qseries-download', 'paperagent-qseries-place'):
    services[name] = subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True).stdout.strip()
pid = subprocess.check_output(['systemctl', 'show', 'paperagent-llm', '-p', 'MainPID', '--value'], text=True).strip()
args = pathlib.Path('/proc', pid, 'cmdline').read_bytes().decode().split('\0')
model_flag = '--model' if '--model' in args else '-m'
loaded = args[args.index(model_flag) + 1]
headers = {'Authorization': 'Bearer ' + deploy_env()['API_TOKEN'], PROTOCOL_HEADER: str(PROTOCOL_VERSION)}
public = {}
for endpoint in ('/v1/tools', '/v1/schema'):
    request = urllib.request.Request('https://api.daylex.it' + endpoint, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        public[endpoint] = {'status': response.status, 'json_nonempty': bool(json.load(response))}
print(json.dumps({'time': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'placement_complete': placement_done, 'placement_preflight': read_json(ROOT / 'placement-preflight.json'),
                  'models': models, 'services': services, 'production_model': loaded,
                  'production_original': loaded == plan['models'][0]['path'], 'public_health': public,
                  'legal_sha256': sha(pathlib.Path('/opt/paperagent/legal/legal.sqlite')),
                  'source_cases_sha256': sha(ROOT / 'comparativo/full/cases.json'),
                  'screening_cases_sha256': sha(ROOT / 'comparativo/screening/cases.json')}, ensure_ascii=False))
