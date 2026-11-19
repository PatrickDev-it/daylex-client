"""Post-rollout checks. Tokens remain on the host; output contains only public/synthetic benchmark data."""
import base64
import concurrent.futures
import hashlib
import json
from pathlib import Path
import statistics
import sys
import time
import urllib.error
import urllib.request

sys.path[:0] = ['/opt/paperagent/api', '/opt/paperagent/retrieval/src']
from paperagent_server.config import read_env_file
from evals.legal_domains import DOMAINS
from evals.temporal_benchmark import request_for
from paperagent_server.legal.library import Library

base = 'http://127.0.0.1:8787'
token = read_env_file(Path('/etc/paperagent/token.env'))['API_TOKEN']
headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}


def call(path, payload=None, auth=True, method=None):
    request = urllib.request.Request(base + path,
                data=json.dumps(payload).encode() if payload is not None else None,
                headers=headers if auth else {}, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            code, data = response.status, json.load(response)
    except urllib.error.HTTPError as error:
        code, data = error.code, json.loads(error.read())
    return {'code': code, 'data': data, 'ms': 1000 * (time.perf_counter() - started)}


library = Library('/opt/paperagent/legal/legal.sqlite')
resolution = call('/v1/legal/resolve', {'act': 'c.p.c.', 'num': '183', 'as_of': '2020-01-01'})
assert resolution['code'] == 200
text = resolution['data']['evidence']['text']
record = call('/v1/legal/citations', {'act': 'c.p.c.', 'num': '183', 'as_of': '2020-01-01',
                                    'start': 0, 'end': min(100, len(text))})
assert record['code'] == 200
assert call('/v1/legal/citations/resolve', record['data'])['data'] == record['data']
assert call('/v1/legal/citations/resolve', {**record['data'], 'quote': 'inventata'})['code'] == 422
assert call('/v1/legal/search', {'query': 'termine', 'as_of': '1900-01-01'})['data']['items'] == []
assert call('/v1/legal/search', {'query': '   '})['code'] == 422
obligation = request_for(library)
evaluated = call('/v1/legal/obligations/evaluate', obligation)
assert evaluated['code'] == 200 and evaluated['data']['due_date'] == '2026-02-11'
assert not evaluated['data']['legal_qualification']

session = 'consolidation-citation-smoke'
raw = b'Il credito di euro 700 non risulta saldato.'
uploaded = call(f'/v1/sessions/{session}/attachments',
                {'name': 'fixture.txt', 'mimeType': 'text/plain', 'data': base64.b64encode(raw).decode()})
assert uploaded['code'] == 200
private = {'source_sha256': hashlib.sha256(raw).hexdigest(), 'page': 1, 'quote': 'euro 700 non risulta saldato'}
assert call(f'/v1/sessions/{session}/citations', private)['code'] == 200
found = call(f'/v1/sessions/{session}/search', {'query': 'credito non saldato', 'mode': 'rrf'})
assert found['code'] == 200 and found['data']['effective_mode'] == 'rrf' and found['data']['items']
assert call('/v1/sessions/foreign-case/search', {'query': 'credito'})['data']['items'] == []
assert call('/v1/sessions/foreign-case/citations', private)['code'] == 422
assert call(f'/v1/sessions/{session}/attachments', method='DELETE')['code'] == 200
assert call(f'/v1/sessions/{session}/citations', private)['code'] == 422
assert call(f'/v1/sessions/{session}/search', {'query': 'credito'})['data']['items'] == []

auth = {path: call(path, {}, auth=False)['code'] for path in (
    '/v1/legal/search', '/v1/legal/citations', '/v1/legal/citations/resolve',
    '/v1/legal/resolve', '/v1/legal/obligations/evaluate', '/v1/sessions/test/citations', '/v1/sessions/test/search')}
assert set(auth.values()) == {401}
loads = []
for concurrency in (1, 4):
    for route in ('/v1/legal/search', '/v1/legal/citations', '/v1/legal/obligations/evaluate'):
        def task(domain):
            if route.endswith('search'):
                payload = {'query': domain.scenarios[0][0], 'limit': 8}
            elif route.endswith('citations'):
                payload = {'act': 'c.p.c.', 'num': '183', 'as_of': '2020-01-01', 'start': 0, 'end': 50}
            else:
                payload = {**obligation, 'area': domain.key, 'sector': domain.label}
            result = call(route, payload)
            return {'domain': domain.key, 'axis': domain.axis, 'code': result['code'], 'ms': result['ms'],
                    'degraded': result['data'].get('degraded'),
                    'effective_mode': result['data'].get('effective_mode')}
        started = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
            rows = list(pool.map(task, DOMAINS))
        assert all(row['code'] == 200 for row in rows), rows
        times = sorted(row['ms'] for row in rows)
        loads.append({'route': route, 'concurrency': concurrency, 'requests': len(rows), 'rows': rows,
                      'p50_ms': statistics.median(times), 'p95_ms': times[45],
                      'requests_per_second': len(rows) / (time.perf_counter() - started),
                      'degraded': sum(bool(row['degraded']) for row in rows)})

root = Path('/opt/paperagent/api/paperagent_server')
actual = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*.py'))}
print(json.dumps({'auth': auth, 'loads': loads, 'files': actual, 'health': call('/health')['data'],
                  'citation_smoke': True, 'private_deleted_and_foreign_refused': True,
                  'legal_qualification': False, 'measurement': 'loopback, shared host, brief technical load'}))
