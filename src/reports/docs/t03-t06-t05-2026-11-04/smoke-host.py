import base64
import json
from pathlib import Path
import sys
import time
import urllib.request

sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server.config import read_env_file

token = read_env_file(Path('/etc/paperagent/token.env'))['API_TOKEN']
headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
base = 'http://127.0.0.1:8787'
session = 'consolidation-agent-fixture'
data = b'Fattura di prova n. 17. Il credito di euro 700 non risulta saldato.'


def request(path, payload=None, method=None):
    return urllib.request.Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                                  headers=headers, method=method)


with urllib.request.urlopen(request(f'/v1/sessions/{session}/attachments', {
        'name': 'fixture.txt', 'mimeType': 'text/plain', 'data': base64.b64encode(data).decode()}), timeout=30) as response:
    response.read()
questions = [
    ('consolidation-historical', "Secondo l'art. 1 L. 742/1969 vigente al 31/07/2014, in quali date era sospeso il decorso dei termini? Rispondi in una frase, senza creare documenti."),
    ('consolidation-gap', "Puoi verificare il testo dell'art. 183 c.p.c. vigente al 01/01/1900 nelle fonti disponibili? Se non è disponibile dichiaralo, senza sostituirlo con la versione attuale. Rispondi in una frase."),
    ('consolidation-retrieval', 'Quale norma disciplina la prescrizione ordinaria dei diritti e quale durata prevede? Consulta le fonti e rispondi in due frasi, senza creare documenti.'),
    (session, "Secondo fixture.txt, quale importo risulta non saldato? Cita il documento e la pagina, rispondendo in una frase senza creare documenti."),
]
results = []
try:
    for scope, prompt in questions:
        started = time.perf_counter()
        events = []
        with urllib.request.urlopen(request('/v1/agent/runs', {
                'sessionId': scope, 'prompt': prompt, 'sourceLinksVersion': 1}), timeout=120) as response:
            for line in response:
                if line.strip():
                    events.append(json.loads(line))
        audits = [event['audit'] for event in events if event['type'] == 'evidence']
        resolvable = True
        for audit in audits:
            sources = {e['source_id'] for e in audit['pack']['sources']}
            citations = {c['id']: c for c in audit['pack']['citations']}
            for claim in audit['claims']:
                resolvable &= not claim['unresolved_ids']
                resolvable &= all(citations[c]['source_id'] in sources for c in claim['citation_ids'])
        results.append({'session': scope, 'prompt': prompt, 'seconds': time.perf_counter() - started,
                        'text': ''.join(e.get('text', '') for e in events if e['type'] == 'text'),
                        'done': any(e['type'] == 'done' for e in events), 'audit_count': len(audits),
                        'ids_resolvable': resolvable, 'errors': [e for e in events if e['type'] == 'error'],
                        'events': events})
finally:
    with urllib.request.urlopen(request(f'/v1/sessions/{session}/attachments', method='DELETE'), timeout=30) as response:
        response.read()
print(json.dumps({'cases': results, 'legal_qualification': False}, ensure_ascii=False))
