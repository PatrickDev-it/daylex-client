"""Explicit user-authorized production start; restore the prior hold if startup fails."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path('/srv/paperagent/operations/production-20261105')
RELEASE = Path('/srv/paperagent/experiments/diagnosis-20261105')
HOLD = Path('/etc/paperagent/production-hold.json')
UNITS = ('paperagent-llm', 'paperagent-api')
sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server.config import deploy_env, read_env_file
from paperagent_server.protocol import PROTOCOL_HEADER, PROTOCOL_VERSION


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def state(unit, key):
    return command('systemctl', 'show', unit, '-p', key, '--value')


def get(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(request, timeout=15) as response:
        return {'status': response.status, 'body': json.load(response)}


def ready(port, timeout=600):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            response = get(f'http://127.0.0.1:{port}/health')
            if response['body'].get('ok') or response['body'].get('status') == 'ok':
                return response['body']
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError('health timeout on port ' + str(port))


def save(name, value):
    (ROOT / (name + '.json')).write_text(json.dumps(value, ensure_ascii=False, indent=2))


if os.geteuid() != 0:
    raise RuntimeError('root required')
ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
if (ROOT / 'before.json').exists():
    raise RuntimeError('existing activation record; inspect before retrying')
manifest = json.loads((RELEASE / 'release-backup/manifest.json').read_text())
for row in manifest['files']:
    assert digest(row['target']) == row['after'], 'installed code drift'
assert digest('/opt/paperagent/legal/legal.sqlite') == manifest['db_after'], 'corpus drift'
assert digest('/etc/paperagent/api.env') == manifest['env_after'], 'config drift'
env = deploy_env()
assert env['LEGAL_QUERY_PLANNING'] == 'on' and env['SEMANTIC_AUDIT_MODE'] == 'off'
llm = read_env_file(Path('/etc/paperagent/llm.env'))
assert llm['LLM_MODEL_PATH'] == '/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf'
assert llm['LLM_PARALLEL'] == '4' and llm['LLM_CTX_SIZE'] == '131072'
assert digest('/opt/paperagent/bin/llama-server') == digest('/opt/paperagent/src/llama.cpp-v0.5.0/build/bin/llama-server')
assert not command('systemctl', 'list-units', '--all', '--plain', '--no-legend', 'paperagent-diagnosis-*')
assert HOLD.is_file() and json.loads(HOLD.read_text())['automatic_release'] is False
expected_dropin = '[Unit]\nConditionPathExists=!' + str(HOLD) + '\n'
for unit in UNITS:
    assert state(unit, 'ActiveState') == 'inactive'
    assert Path('/etc/systemd/system', unit + '.service.d/90-daylex-production-hold.conf').read_text() == expected_dropin
before = {'time': time.time(), 'authorization': 'User explicitly requests production API start with implemented updates',
          'units': {unit: {'active': state(unit, 'ActiveState'), 'enabled': state(unit, 'UnitFileState')} for unit in UNITS},
          'hold_sha256': digest(HOLD), 'model_path': llm['LLM_MODEL_PATH'],
          'features': {key: env[key] for key in ('LEGAL_QUERY_PLANNING', 'SEMANTIC_AUDIT_MODE')}}
shutil.copy2(HOLD, ROOT / 'hold-before.json')
save('before', before)
try:
    assert digest(HOLD) == before['hold_sha256']
    HOLD.unlink()  # only the explicitly authorized manual hold; its condition drop-ins remain reusable
    command('systemctl', 'enable', *UNITS)
    command('systemctl', 'start', 'paperagent-retrieval')
    command('systemctl', 'start', 'paperagent-llm')
    model_health = ready(8081)
    print('MODEL_READY', flush=True)
    command('systemctl', 'start', 'paperagent-api')
    api_health = ready(8787)
    headers = {'Authorization': 'Bearer ' + env['API_TOKEN'], PROTOCOL_HEADER: str(PROTOCOL_VERSION)}
    public = {}
    for path in ('/v1/tools', '/v1/schema'):
        response = get('https://api.daylex.it' + path, headers)
        public[path] = {'status': response['status'], 'nonempty': bool(response['body'])}
        assert public[path]['status'] == 200 and public[path]['nonempty']
    assert not HOLD.exists()
    assert all(state(unit, 'ActiveState') == 'active' and state(unit, 'UnitFileState') == 'enabled' for unit in UNITS)
    save('started', {'time': time.time(), 'model': model_health, 'api': api_health,
                     'public': public, 'hold_released': True, 'enabled': list(UNITS)})
    print(json.dumps({'started': True, 'public': public, 'hold_released': True}), flush=True)
except BaseException as exc:
    for unit in reversed(UNITS):
        subprocess.run(['systemctl', 'stop', unit], capture_output=True)
    shutil.copy2(ROOT / 'hold-before.json', HOLD)
    for unit in UNITS:
        if before['units'][unit]['enabled'] == 'disabled':
            subprocess.run(['systemctl', 'disable', unit], capture_output=True)
    save('startup-error', {'type': type(exc).__name__, 'message': str(exc), 'hold_restored': HOLD.exists()})
    raise
