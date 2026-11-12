"""Synthetic read-only API runs on the host; credentials never leave deploy_env()."""
import json
import sys
import time
import urllib.request
import uuid

sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server.config import deploy_env

env = deploy_env()
base = 'http://127.0.0.1:' + env['API_PORT']
headers = {'Authorization': 'Bearer ' + env['API_TOKEN'], 'Content-Type': 'application/json'}
cases = [
    ('saldo', 'Rispondi in una frase per lo studio: la fattura è di 1.000,00 euro e il cliente ha ricevuto un acconto di 200,00 euro. Qual è il credito residuo?'),
    ('lettura', 'Rispondi soltanto alla domanda, senza creare documenti. Il contratto dice: «Il debitore non deve pagare prima della consegna». È previsto il pagamento prima della consegna?'),
]
results = []
for label, prompt in cases:
    started = time.perf_counter()
    payload = {'sessionId': 'phase0-smoke-' + uuid.uuid4().hex, 'prompt': prompt, 'history': [], 'attachments': []}
    request = urllib.request.Request(base + '/v1/agent/runs', data=json.dumps(payload).encode(), headers=headers)
    events = []
    with urllib.request.urlopen(request, timeout=240) as response:
        for line in response:
            if line.strip():
                events.append(json.loads(line))
    reply = '\n'.join(e.get('text', '') for e in events if e.get('type') == 'text')
    safe = not any(e.get('type') in ('error', 'tool_call') for e in events)
    expected = ('800' in reply) if label == 'saldo' else ('non' in reply.lower() or reply.lower().startswith('no'))
    results.append({'case': label, 'seconds': time.perf_counter()-started,
                    'done': any(e.get('type') == 'done' for e in events), 'safe': safe,
                    'expectedValueOrNegation': expected, 'reply': reply,
                    'errors': [e for e in events if e.get('type') == 'error']})
print(json.dumps({'passed': all(r['done'] and r['safe'] and r['expectedValueOrNegation'] for r in results),
                  'cases': results}, ensure_ascii=False, indent=2))
if not all(r['done'] and r['safe'] and r['expectedValueOrNegation'] for r in results):
    raise SystemExit(1)
