"""Final public deployment evidence; no environment secrets or private session contents."""
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import urllib.request

sys.path[:0] = ['/opt/paperagent/api', '/opt/paperagent/retrieval/src']
from evals.consolidation_benchmark import measure
from paperagent_server.legal.library import Library

root = Path('/opt/paperagent/retrieval')
db_path = Path('/opt/paperagent/legal/legal.sqlite')
with tempfile.TemporaryDirectory(prefix='daylex-final-conformance-') as temp:
    conformance = measure(Library(db_path), Path(temp))
assert conformance['passed'] == conformance['controls'] == 1776
services = {}
for service in ('paperagent-api', 'paperagent-retrieval', 'paperagent-llm'):
    process = subprocess.run(['systemctl', 'show', service, '-p', 'ActiveState', '-p', 'SubState',
                              '-p', 'MemoryCurrent', '-p', 'TasksCurrent', '-p', 'CPUQuotaPerSecUSec',
                              '-p', 'MemoryMax', '-p', 'User'], capture_output=True, check=True)
    services[service] = dict(line.split('=', 1) for line in process.stdout.decode().splitlines() if '=' in line)
with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as db:
    counts = {table: db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
              for table in ('acts', 'articles', 'rulings', 'legal_versions')}
logs = {}
for service in ('paperagent-retrieval-build', 'paperagent-retrieval-build-resume'):
    logs[service] = subprocess.run(['journalctl', '-u', service, '--no-pager', '-o', 'cat'],
                                    capture_output=True, check=True).stdout.decode()
gpu = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total,memory.used,utilization.gpu',
                       '--format=csv,noheader,nounits'], capture_output=True, check=True).stdout.decode().strip()
health = json.load(urllib.request.urlopen('http://127.0.0.1:8787/health'))
assert health['ok'] and health['activeRuns'] == health['generating'] == health['queued'] == 0
print(json.dumps({'collected_at': datetime.now(UTC).isoformat(), 'conformance': conformance,
                  'health': health, 'services': services, 'gpu_idle_snapshot': gpu, 'corpus_counts': counts,
                  'corpus_sha256': hashlib.sha256(db_path.read_bytes()).hexdigest(),
                  'index_manifest': json.loads((root / 'index/manifest.json').read_text()),
                  'models_manifest': json.loads((root / 'models.json').read_text()), 'build_logs': logs}))
