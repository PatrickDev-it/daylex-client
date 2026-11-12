"""Copy the verified API package into the separate worker, then prove index idempotence."""
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.request

root = Path('/opt/paperagent/retrieval')
package = root / 'src/paperagent_server'
stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
staged = root / ('package-' + stamp)
shutil.copytree('/opt/paperagent/api/paperagent_server', staged, ignore=shutil.ignore_patterns('__pycache__'))
backup = root / ('package-before-' + stamp)
os.replace(package, backup)
os.replace(staged, package)
subprocess.run(['systemctl', 'restart', 'paperagent-retrieval'], check=True)
for attempt in range(20):
    try:
        health = json.load(urllib.request.urlopen('http://127.0.0.1:8086/health', timeout=2))
        break
    except OSError:
        time.sleep(.5)
else:
    raise RuntimeError('retrieval worker not ready')
index = root / 'index'
def hashes():
    return {name: hashlib.sha256((index / name).read_bytes()).hexdigest()
            for name in ('manifest.json', 'records.json', 'vectors.npy', 'embedding-cache.sqlite')}
before = hashes()
env = {**os.environ, 'OPENBLAS_NUM_THREADS': '1', 'TOKENIZERS_PARALLELISM': 'false'}
build = subprocess.run([str(root / 'venv/bin/python'), '-m', 'paperagent_server.retrieval_runtime',
                        '--root', str(root), '--index', str(index), '--build', '/opt/paperagent/legal/legal.sqlite'],
                       cwd=root / 'src', env=env, capture_output=True, timeout=120)
assert build.returncode == 0, build.stderr.decode()
assert json.loads(build.stdout)['unchanged'] is True
after = hashes()
assert before == after
print(json.dumps({'worker_backup': str(backup), 'health': health, 'index_before': before,
                  'index_after': after, 'repeat_build': json.loads(build.stdout),
                  'worker_files': {p.relative_to(package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in sorted(package.rglob('*.py'))}}))
