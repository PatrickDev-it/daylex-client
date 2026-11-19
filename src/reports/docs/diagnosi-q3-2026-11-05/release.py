"""Reversible RFC035 release. Does not start production API/LLM or remove their hold."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source-release'))
from deploy.production_hold import held
from paperagent_server.config import deploy_env
from paperagent_server.legal.jobs import Jobs, atomic_write, digest
from paperagent_server.legal.pipeline import publish
from paperagent_server.legal.verify import verify

API = Path('/opt/paperagent/api')
TARGET = Path('/opt/paperagent/legal/legal.sqlite')
ENV = Path('/etc/paperagent/api.env')
OVERRIDE = Path('/etc/systemd/system/paperagent-retrieval.service.d/41-rfc035.conf')
PRIOR_OVERRIDE = OVERRIDE.with_name('40-rfc034.conf')
OLD_SHA = 'abc4b704dc202a6a3be67ba09287765e70ad231295ba57a9ce8a1730af08d5f7'
OLD_RELEASE = '90ee56df3841fa6bb3ca26b05cf37e26650da94818b4a8e0b4468877ec76b305'
DB = Path(json.loads((R / 'results/generation.json').read_text())['path'])
GENERATION = DB.parent.name
INDEX = Path('/opt/paperagent/retrieval/generations') / GENERATION
OVERRIDE_TEXT = ('[Service]\nExecStart=\nExecStart=/opt/paperagent/retrieval/venv/bin/python '
                 '-m paperagent_server.retrieval_runtime --root /opt/paperagent/retrieval --index '
                 + str(INDEX) + ' --threads 4 --port 8086\n')
BACKUP = R / 'release-backup'
FILES = ('paperagent_server/semantic_audit.py', 'paperagent_server/legal/catalog.py',
         'paperagent_server/legal/query_plan.py', 'paperagent_server/legal/temporal.py',
         'paperagent_server/legal/router.py', 'paperagent_server/legal/library.py',
         'paperagent_server/provenance.py')


def inactive():
    if not held():
        raise RuntimeError('production hold absent')
    for name in ('paperagent-api', 'paperagent-llm', 'paperagent-diagnosis-guard'):
        if subprocess.run(['systemctl', 'is-active', '--quiet', name]).returncode == 0:
            raise RuntimeError('active production or unfinished laboratory: ' + name)


def health(expected):
    for _ in range(60):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8086/health', timeout=3) as response:
                data = json.load(response)
            if data.get('release_id') == expected:
                return data
        except (OSError, ValueError):
            pass
        time.sleep(1)
    raise RuntimeError('retrieval identity/health mismatch')


def cmd(*args):
    subprocess.run(args, check=True, capture_output=True)


def receipt(action, **data):
    with (R / 'results/release-events.jsonl').open('a') as stream:
        stream.write(json.dumps({'action': action, 'time': time.time(), **data}) + '\n')


def write(path, data, mode=0o644, uid=0, gid=0):
    atomic_write(path, data)
    os.chmod(path, mode)
    os.chown(path, uid, gid)


def prepared():
    if BACKUP.exists():
        raise RuntimeError('immutable backup already exists')
    # Decision remains explicit and includes all failed/limited tests, not just a favourable aggregate.
    decision = json.loads((R / 'results/activation-decision.json').read_text())
    if not decision['technical_activation'] or decision['semantic_qualification']:
        raise RuntimeError('activation criteria not met or semantic qualification misrepresented')
    restored = json.loads((R / 'restored.json').read_text())
    if restored['config_drift'] or not restored['production_held_off']:
        raise RuntimeError('restore not verified')
    for key in ('audited-v2', 'blind'):
        if not json.loads((R / 'results' / key / 'guided-summary.json').read_text())['technical_gate']:
            raise RuntimeError('retrieval gate failed')
    operations = json.loads((R / 'results/operational.json').read_text())
    load = json.loads((R / 'results/load-four-accepted.json').read_text())
    smoke_passed = len(operations['smoke']) == 3 and all(
        row['status_code'] == 200 and not row['errors'] for row in operations['smoke'])
    if not smoke_passed or not operations.get('passed_routes') or not load.get('passed_transport'):
        raise RuntimeError('operational check failed')
    if digest(TARGET) != OLD_SHA or OVERRIDE.exists():
        raise RuntimeError('baseline drift')
    verify(DB, DB.parent / 'raw')
    index_manifest = json.loads((R / 'index/manifest.json').read_text())
    if index_manifest['release_id'] != GENERATION:
        raise RuntimeError('index generation mismatch')
    for name, sha in index_manifest['files'].items():
        if digest(R / 'index' / name) != sha:
            raise RuntimeError('index corrupt')
    rows = []
    for name in FILES:
        target, source = API / name, R / 'source-release' / name
        if digest(target) != digest(R / 'source' / name):
            raise RuntimeError('baseline code drift: ' + name)
        st = target.stat()
        rows.append({'target': str(target), 'source': str(source), 'before': digest(target),
                     'after': digest(source), 'mode': st.st_mode & 0o777, 'uid': st.st_uid, 'gid': st.st_gid})
    env_before = ENV.read_text()
    env_after = env_before
    for key, old, new in (('LEGAL_QUERY_PLANNING', 'off', 'on'), ('SEMANTIC_AUDIT_MODE', 'off', 'off')):
        declarations = re.findall(r'^' + key + r'=(.*)$', env_before, re.M)
        if declarations not in ([], [old]) or deploy_env().get(key, 'off') != old:
            raise RuntimeError('unexpected feature configuration: ' + key)
        if declarations:
            env_after = re.sub(r'^' + key + r'=.*$', key + '=' + new, env_after, flags=re.M)
        else:
            env_after = env_after.rstrip('\n') + '\n' + key + '=' + new + '\n'
    BACKUP.mkdir(mode=0o700)
    for i, row in enumerate(rows):
        row['backup'] = str(BACKUP / str(i))
        shutil.copy2(row['target'], row['backup'])
    shutil.copy2(TARGET, BACKUP / 'legal.sqlite')
    shutil.copy2(ENV, BACKUP / 'api.env')
    write(BACKUP / 'api-after.env', env_after.encode(), 0o600)
    st = ENV.stat()
    manifest = {'files': rows, 'prior_override_sha256': digest(PRIOR_OVERRIDE),
                'db_before': OLD_SHA, 'db_after': digest(DB),
                'env_before': digest(ENV), 'env_after': digest(BACKUP / 'api-after.env'),
                'env_mode': st.st_mode & 0o777, 'env_uid': st.st_uid, 'env_gid': st.st_gid}
    (BACKUP / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    INDEX.mkdir(parents=True, exist_ok=True)
    for name in ('vectors.npy', 'records.json', 'manifest.json'):
        source = R / 'index' / name
        if (INDEX / name).exists() and digest(INDEX / name) != digest(source):
            raise RuntimeError('existing index differs')
        if not (INDEX / name).exists():
            shutil.copyfile(source, INDEX / name)
        os.chmod(INDEX / name, 0o644)
    os.chmod(INDEX, 0o755)
    receipt('prepare', release_id=GENERATION, changed_files=len(rows))


def install(action):
    manifest = json.loads((BACKUP / 'manifest.json').read_text())
    if digest(PRIOR_OVERRIDE) != manifest['prior_override_sha256']:
        raise RuntimeError('prior override drift')
    for row in manifest['files']:
        if digest(Path(row['target'])) not in (row['before'], row['after']):
            raise RuntimeError('external code drift')
        if digest(Path(row['source'])) != row['after'] or digest(Path(row['backup'])) != row['before']:
            raise RuntimeError('source/backup drift')
    if digest(ENV) not in (manifest['env_before'], manifest['env_after']):
        raise RuntimeError('external config drift')
    if digest(TARGET) not in (manifest['db_before'], manifest['db_after']):
        raise RuntimeError('external corpus drift')
    if OVERRIDE.exists() and OVERRIDE.read_text() != OVERRIDE_TEXT:
        raise RuntimeError('external override drift')
    cmd('systemctl', 'stop', 'paperagent-retrieval')
    for row in manifest['files']:
        source = Path(row['source'] if action == 'apply' else row['backup'])
        write(Path(row['target']), source.read_bytes(), row['mode'], row['uid'], row['gid'])
    if action == 'apply':
        jobs = Jobs(R / 'acquisition')
        try:
            with jobs.writer():
                publish(jobs, DB, TARGET)
        finally:
            jobs.close()
        write(OVERRIDE, OVERRIDE_TEXT.encode())
        expected, env_path = GENERATION, BACKUP / 'api-after.env'
    else:
        write(TARGET, (BACKUP / 'legal.sqlite').read_bytes())
        OVERRIDE.unlink(missing_ok=True)
        expected, env_path = OLD_RELEASE, BACKUP / 'api.env'
    write(ENV, env_path.read_bytes(), manifest['env_mode'], manifest['env_uid'], manifest['env_gid'])
    cmd('systemctl', 'daemon-reload')
    cmd('systemctl', 'start', 'paperagent-retrieval')
    checked = health(expected)
    inactive()
    receipt(action, release_id=expected, db_sha256=digest(TARGET), health=checked,
            production_held_off=True, guided_enabled=action == 'apply', semantic_enabled=False)
    print(json.dumps({'action': action, 'release_id': expected, 'production_held_off': True}))


if __name__ == '__main__':
    if os.geteuid() != 0:
        raise RuntimeError('root required')
    inactive()
    action = sys.argv[1]
    if action == 'prepare':
        prepared()
    elif action in ('apply', 'rollback'):
        try:
            install(action)
        except Exception as exc:
            receipt(action + '-failed', error=str(exc))
            if action == 'apply':
                install('rollback')
            raise
    else:
        raise ValueError('unknown action')
