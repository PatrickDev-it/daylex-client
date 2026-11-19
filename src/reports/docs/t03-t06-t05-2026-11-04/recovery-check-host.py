"""Read-only rollback readiness and a real closed-port fallback; no service outage."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.retrieval import LocalBackend

backup = Path('/opt/paperagent/api-backups/paperagent_server.20261104T163032Z')
files = {p.relative_to(backup).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in sorted(backup.rglob('*.py'))}
env = Path('/opt/paperagent/api-backups/api.env.20261104T163032Z')
assert env.is_file() and env.stat().st_mode & 0o777 == 0o600
fallback = LegalProvider(Library('/opt/paperagent/legal/legal.sqlite'),
                         backend=LocalBackend('http://127.0.0.1:1')).retrieve('prescrizione ordinaria', mode='dense')
assert fallback.effective_mode == 'bm25' and fallback.degraded and fallback.items
public = {}
for endpoint in ('/v1/legal/search', '/v1/legal/citations', '/v1/sessions/foreign-case/search'):
    req = urllib.request.Request('https://api.daylex.it' + endpoint, data=b'{}',
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            public[endpoint] = response.status
    except urllib.error.HTTPError as exc:
        public[endpoint] = exc.code
assert set(public.values()) == {401}
print(json.dumps({'api_backup': str(backup), 'backup_files': files, 'env_backup_present_private': True,
                  'env_backup': str(env), 'fallback': {'mode': fallback.effective_mode,
                  'reason': fallback.degraded, 'items': len(fallback.items)}, 'public_auth': public,
                  'rollback_executed': False}))
