"""Post-release evidence, identity, restoration and configured feature checks."""
import hashlib
import json
import sqlite3
import subprocess
import sys
import urllib.request
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, '/opt/paperagent/api')
sys.path.insert(1, str(R / 'source-release'))
from deploy.production_hold import held
from paperagent_server.config import deploy_env
from paperagent_server.legal.verify import verify


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


checks = {}
manifest = json.loads((R / 'release-backup/manifest.json').read_text())
restored = json.loads((R / 'restored.json').read_text())
checks['guard_restored_without_drift_before_release'] = restored['config_drift'] == [] and restored['production_held_off']
checks['persistent_production_hold'] = held()
checks['no_needrestart_override'] = not Path('/etc/needrestart/conf.d/99-paperagent-diagnosis-experiment.conf').exists()
units = ('paperagent-api', 'paperagent-llm', 'paperagent-diagnosis-guard', 'paperagent-diagnosis-model',
         'paperagent-diagnosis-api', 'paperagent-diagnosis-retrieval', 'paperagent-diagnosis-eval',
         'paperagent-diagnosis-followups', 'paperagent-diagnosis-audited', 'paperagent-diagnosis-blind',
         'paperagent-diagnosis-operational', 'paperagent-diagnosis-loadfour', 'paperagent-diagnosis-control',
         'paperagent-diagnosis-trace', 'paperagent-diagnosis-final', 'paperagent-diagnosis-accepted')
states = {u: subprocess.run(['systemctl', 'show', u, '-p', 'ActiveState', '--value'],
                           capture_output=True, text=True).stdout.strip() for u in units}
for name, state in states.items():
    checks['inactive:' + name] = state in ('inactive', '')
env = deploy_env()
checks['guided_configured_on'] = env.get('LEGAL_QUERY_PLANNING') == 'on'
checks['semantic_configured_off'] = env.get('SEMANTIC_AUDIT_MODE') == 'off'
checks['api_config_matches_release'] = sha('/etc/paperagent/api.env') == manifest['env_after']
for name, digest in json.loads((R / 'config-hashes.json').read_text()).items():
    if name != 'api.env':
        checks['unchanged_config:' + name] = sha('/etc/paperagent/' + name) == digest
for row in manifest['files']:
    checks['installed:' + Path(row['target']).relative_to('/opt/paperagent/api').as_posix()] = sha(row['target']) == row['after']
checks['original_Q3'] = sha('/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf') == 'c0b7c3038681ed2e3040456c1dd45f9858b6c2290bed172c70388a94874f3eee'
target = Path('/opt/paperagent/legal/legal.sqlite')
checks['installed_corpus_hash'] = sha(target) == manifest['db_after']
candidate = Path(json.loads((R / 'results/generation.json').read_text())['path'])
verified = verify(target, candidate.parent / 'raw')
with sqlite3.connect('file:' + str(R / 'release-backup/legal.sqlite') + '?mode=ro', uri=True) as old, sqlite3.connect(
        'file:' + str(target) + '?mode=ro', uri=True) as new:
    for table, query in {
        'acts': 'SELECT key,title,urn,kind,number,year,part,vigenza,source,main FROM acts',
        'articles': 'SELECT a.key,t.num,t.label,t.rubrica,t.text FROM articles t JOIN acts a ON a.id=t.act_id',
        'rulings': 'SELECT * FROM rulings', 'gaps': 'SELECT * FROM gaps',
        'history': 'SELECT * FROM legal_versions',
    }.items():
        checks['preserved_' + table] = set(old.execute(query)) <= set(new.execute(query))
with urllib.request.urlopen('http://127.0.0.1:8086/health', timeout=5) as response:
    retrieval = json.load(response)
checks['retrieval_release_healthy'] = retrieval['release_id'] == candidate.parent.name
index = Path('/opt/paperagent/retrieval/generations') / candidate.parent.name
index_manifest = json.loads((index / 'manifest.json').read_text())
for name, digest in index_manifest['files'].items():
    checks['index:' + name] = sha(index / name) == digest
events = [json.loads(line) for line in (R / 'results/release-events.jsonl').read_text().splitlines()]
checks['apply_rollback_apply_verified'] = [e['action'] for e in events if e['action'] in ('apply', 'rollback')][-3:] == ['apply', 'rollback', 'apply']
checks['temporary_access_keys_revoked'] = not any(not line.startswith('#') and line.strip() for line in (R / 'keys.tsv').read_text().splitlines())
result = {'checks': checks, 'passed': all(checks.values()), 'services': states,
          'db_sha256': sha(target), 'release_id': candidate.parent.name, 'counts': verified['counts'],
          'retrieval': retrieval, 'public_api': 'intentionally_held_off_not_claimed_healthy'}
(R / 'results/final-verification.json').write_text(json.dumps(result, indent=2))
print(json.dumps({'passed': result['passed'], 'checks': len(checks), 'failed': [k for k,v in checks.items() if not v]}))
assert result['passed']
