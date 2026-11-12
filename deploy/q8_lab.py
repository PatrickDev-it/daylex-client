"""Isolated, reversible Q8 experiment. Run only on the dedicated Linux server as root."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

if __package__:
    from .production_hold import held
else:
    from production_hold import held

ROOT = Path('/srv/paperagent/experiments/q8-20261104')
API = Path('/opt/paperagent/api')
BUILD = Path('/opt/paperagent/src/llama.cpp-v0.5.0/build/bin')
BASELINE = Path('/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf')
PYTHON = str(API / 'venv/bin/python')
PREFIX = 'paperagent-q8'
LAB_KINDS = ('eval', 'imatrix', 'quantize', 'api', 'model')
LAB_UNITS = tuple(PREFIX + '-' + kind for kind in LAB_KINDS)


def name(kind: str):
    return PREFIX + '-' + kind


def configure(root: Path, prefix: str):
    """One explicit experiment context per controller process; legacy defaults stay unchanged."""
    global ROOT, PREFIX, LAB_UNITS
    base = Path('/srv/paperagent/experiments')
    if root.resolve() != root or not root.is_relative_to(base) or root == base:
        raise ValueError('Experiment root must be a real path under the dedicated experiments directory')
    if not re.fullmatch(r'paperagent-[a-z0-9]+', prefix):
        raise ValueError('Invalid experiment service prefix')
    legacy = base / 'q8-20261104'
    if (root == legacy) != (prefix == 'paperagent-q8'):
        raise ValueError('Legacy Q8 root and namespace cannot be reused separately')
    ROOT, PREFIX = root, prefix
    LAB_UNITS = tuple(name(kind) for kind in LAB_KINDS)


def run(*args: str, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def record(name: str, data):
    target = ROOT / (name + '.json')
    temporary = target.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    temporary.replace(target)


def active(unit: str) -> bool:
    return subprocess.run(['systemctl', 'is-active', '--quiet', unit], check=False).returncode == 0


def stop(*units: str):
    for unit in units:
        state = subprocess.run(['systemctl', 'show', unit, '-p', 'ActiveState', '--value'],
                               text=True, capture_output=True, check=False).stdout.strip()
        if state in ('active', 'activating', 'deactivating', 'reloading', 'failed'):
            run('systemctl', 'stop', unit)


def unit(name: str, command: list[str], *, memory='80G', props=()):
    stop(name)
    subprocess.run(['systemctl', 'reset-failed', name], capture_output=True, check=False)
    run('systemd-run', '--unit=' + name, '--collect', '--property=MemoryMax=' + memory,
        '--property=StandardOutput=append:' + str(ROOT / (name + '.log')),
        '--property=StandardError=append:' + str(ROOT / (name + '.log')),
        *['--property=' + p for p in props], *command)


def production_api_port() -> int:
    sys.path.insert(0, str(API))
    from paperagent_server.config import deploy_env
    return int(deploy_env()['API_PORT'])


def wait_health(port: int, timeout=600):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=5) as r:
                data = json.load(r)
            if data.get('status') == 'ok' or data.get('ok'):
                return data
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError(f'Health timeout port {port}')


def public_probe():
    sys.path.insert(0, str(API))
    from paperagent_server.config import deploy_env
    from paperagent_server.protocol import PROTOCOL_HEADER, PROTOCOL_VERSION
    headers = {'Authorization': 'Bearer ' + deploy_env()['API_TOKEN'], PROTOCOL_HEADER: str(PROTOCOL_VERSION)}
    checks = {}
    for path in ('/v1/tools', '/v1/schema'):
        request = urllib.request.Request('https://api.daylex.it' + path, headers=headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
            checks[path] = {'status': response.status, 'json_nonempty': bool(payload)}
    if not all(c['status'] == 200 and c['json_nonempty'] for c in checks.values()):
        raise RuntimeError('Public health probe failed')
    record('public-health', {'time': time.time(), 'checks': checks})
    print('PUBLIC_HEALTH', json.dumps(checks), flush=True)


def remove_owned_file(path: Path, expected: str):
    if path.exists():
        if path.read_text() != expected:
            raise RuntimeError('Protection changed externally; refusing removal')
        path.unlink()


def prepare():
    ROOT.mkdir(parents=True, exist_ok=True)
    backup = ROOT / 'backup'
    backup.mkdir(mode=0o700, exist_ok=True)
    for name in ('common.env', 'api.env', 'llm.env', 'token.env'):
        target = backup / name
        if not target.exists():
            shutil.copyfile('/etc/paperagent/' + name, target)
            target.chmod(0o600)
    token = ROOT / 'token.env'
    if not token.exists():
        token.write_text('API_TOKEN=' + secrets.token_hex(32) + '\n')
        token.chmod(0o600)
    (ROOT / 'keys.tsv').touch()
    (ROOT / 'fascicoli').mkdir(mode=0o700, exist_ok=True)
    state = {name: active(name) for name in ('paperagent-api', 'paperagent-llm')}
    if not (ROOT / 'initial-state.json').exists():
        record('initial-state', state)
    record('config-hashes', {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in backup.iterdir()})
    print('PREPARED', json.dumps(state))


def restore():
    stop(*LAB_UNITS)
    # Production configuration was never overwritten. Refuse silent configuration drift.
    hashes = json.loads((ROOT / 'config-hashes.json').read_text())
    drift = [name for name, sha in hashes.items()
             if hashlib.sha256(Path('/etc/paperagent', name).read_bytes()).hexdigest() != sha]
    if drift:
        record('restore-config-drift', drift)
    initial = json.loads((ROOT / 'initial-state.json').read_text())
    if held():
        stop('paperagent-api', 'paperagent-llm')
        health = {'production_held_off': True}
    else:
        for service in ('paperagent-llm', 'paperagent-api'):
            if initial[service]:
                run('systemctl', 'start', service)
        health = wait_health(production_api_port()) if initial['paperagent-api'] else {'initial_api_off': True}
    record('restored', {'time': time.time(), 'health': health, 'config_drift': drift,
                        'production_held_off': held()})
    print('RESTORED', json.dumps(health))


def offline(*, restore_command: str | None = None):
    if not (ROOT / 'config-hashes.json').exists():
        raise RuntimeError('Run prepare before offline')
    if held():
        if active('paperagent-api') or active('paperagent-llm'):
            raise RuntimeError('Production hold requires both services inactive')
        health = {'production_held_off': True}
    else:
        health = wait_health(production_api_port())
    if any(health.get(k, 0) for k in ('activeRuns', 'inFlightRequests', 'generating', 'queued')):
        raise RuntimeError('Production has active requests')
    script = str(Path(__file__).resolve())
    if PREFIX != 'paperagent-q8' and not restore_command:
        raise RuntimeError('An explicit restore entry point is required for a new experiment')
    if active(name('guard')):
        raise RuntimeError('A healthy restore guard already exists')
    unit(name('guard'), ['/usr/bin/sleep', '129600'], memory='128M', props=(
        'Requires=paperagent-priority.service', 'After=paperagent-priority.service',
        'ExecStopPost=' + (restore_command or '/usr/bin/python3 ' + script + ' restore'), 'TimeoutStopSec=900'))
    stop('paperagent-api', 'paperagent-llm')
    record('offline', {'time': time.time(), 'before': health})
    print('OFFLINE_WITH_RESTORE_GUARD')


def model(path: Path, layers: int, slots: int, context: int):
    command = [str(BUILD / 'llama-server'), '--model', str(path), '--alias', 'qwen3.8-27b',
               '--host', '127.0.0.1', '--port', '8082', '--n-gpu-layers', str(layers),
               '--flash-attn', 'on', '--ctx-size', str(context * slots), '--parallel', str(slots),
               '--no-kv-unified', '--cache-type-k', 'q4_0', '--cache-type-v', 'q4_0',
               '--batch-size', '2048', '--ubatch-size', '512', '--threads', '12',
               '--threads-batch', '12', '--load-mode', 'none', '--cache-ram', '0',
               '--jinja', '--metrics', '--no-webui', '--seed', '20261104']
    start_model(path, command)


def start_model(path: Path, command: list[str], *, memory='80G', props=()):
    if not active(name('guard')) or active('paperagent-api') or active('paperagent-llm'):
        raise RuntimeError('Model experiments require guard and production offline')
    if not path.is_file() or path.stat().st_size < 1_000_000_000:
        raise ValueError('Missing or incomplete model')
    stop(name('api'))
    unit(name('model'), command, memory=memory, props=('Requires=' + name('guard') + '.service', *props))
    health = wait_health(8082)
    record('current-model', {'path': str(path), 'command': command, 'health': health})
    print('MODEL_READY', path.name)


def api():
    if not active(name('model')):
        raise RuntimeError('Start the isolated model first')
    # Import the installed configuration parser: one source of environment semantics.
    sys.path.insert(0, str(API))
    from paperagent_server.config import deploy_env, read_env_file
    env = deploy_env()
    env.update(read_env_file(ROOT / 'token.env'))
    env.update(LLM_PORT='8082', API_PORT='8788', RUN_LOG=str(ROOT / 'runs.jsonl'),
               FASCICOLI_DIR=str(ROOT / 'fascicoli'), ACCESS_KEYS=str(ROOT / 'keys.tsv'))
    # Any separately configured intent endpoint must use the same experimental model.
    if env.get('CAPABILITY_LLM_URL'):
        env['CAPABILITY_LLM_URL'] = 'http://127.0.0.1:8082'
    path = ROOT / 'api.env'
    path.write_text(''.join(f'{k}={v}\n' for k, v in env.items()))
    path.chmod(0o600)
    unit(name('api'), [PYTHON, '-m', 'uvicorn', 'paperagent_server.app:app',
         '--host', '127.0.0.1', '--port', '8788', '--no-access-log'], memory='8G',
         props=('EnvironmentFile=' + str(path), 'WorkingDirectory=' + str(API),
                'Requires=' + name('guard') + '.service'))
    print('API_READY', json.dumps(wait_health(8788)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'offline', 'restore', 'model', 'api', 'finish'))
    parser.add_argument('--model', type=Path, default=BASELINE)
    parser.add_argument('--layers', type=int, default=999)
    parser.add_argument('--slots', type=int, default=1)
    parser.add_argument('--context', type=int, default=32768)
    args = parser.parse_args()
    if os.geteuid() != 0 or not API.is_dir():
        raise RuntimeError('Dedicated server, root required')
    if args.action == 'model':
        model(args.model.resolve(), args.layers, args.slots, args.context)
    elif args.action == 'finish':
        if active(name('guard')):
            stop(name('guard'))
        else:
            restore()
    else:
        globals()[args.action]()


if __name__ == '__main__':
    main()
