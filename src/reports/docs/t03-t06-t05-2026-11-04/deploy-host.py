"""Atomic API rollout with a separate, restorable environment snapshot."""
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request

health = json.load(urllib.request.urlopen('http://127.0.0.1:8086/health', timeout=3))
assert health['chunks'] == 41583
stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
env = Path('/etc/paperagent/api.env')
backup = Path('/opt/paperagent/api-backups') / ('api.env.' + stamp)
shutil.copyfile(env, backup)
os.chmod(backup, 0o600)
settings = {'PAPERAGENT_RETRIEVAL_URL': 'http://127.0.0.1:8086',
            'PAPERAGENT_RETRIEVAL_MODE': 'dense', 'PAPERAGENT_CASE_RETRIEVAL_MODE': 'rrf'}
lines = [line for line in env.read_text().splitlines() if line.split('=', 1)[0].strip() not in settings]
lines.extend(f'{key}={value}' for key, value in settings.items())
tmp = env.with_suffix('.consolidation.tmp')
tmp.write_text('\n'.join(lines) + '\n')
mode = env.stat()
os.chmod(tmp, mode.st_mode & 0o777)
os.chown(tmp, mode.st_uid, mode.st_gid)
os.replace(tmp, env)
archive = Path('/opt/paperagent/retrieval/deploy-source.tar.gz')
shutil.copyfile('/tmp/daylex-consolidation-final.tar.gz', archive)
result = subprocess.run(['bash', '/opt/paperagent/retrieval/src/deploy/rollout-api.sh', str(archive)],
                        capture_output=True)
if result.returncode:
    shutil.copyfile(backup, env)
    os.chmod(env, mode.st_mode & 0o777)
    os.chown(env, mode.st_uid, mode.st_gid)
    subprocess.run(['systemctl', 'restart', 'paperagent-api'], check=True)
    raise RuntimeError(result.stdout.decode() + result.stderr.decode())
subprocess.run(['systemctl', 'enable', 'paperagent-retrieval'], capture_output=True, check=True)
print(json.dumps({'environment_backup': str(backup), 'settings': settings,
                  'rollout': result.stdout.decode(), 'stderr': result.stderr.decode()}))
