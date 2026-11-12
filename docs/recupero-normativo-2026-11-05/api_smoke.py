"""Dedicated-only public synthetic API smoke; not a legal quality benchmark."""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0, str(ROOT / 'source-final'))
from paperagent_server import client

async def main():
    out = {'purpose': 'integration_only_not_legal_qualification', 'runs': []}
    async with client.connect('http://127.0.0.1:8788', str(ROOT / 'token.env')) as http:
        out['health'] = await client.provenance(http)
        out['routes'] = {}
        for path in ('/v1/tools', '/v1/schema'):
            response = await http.get(path)
            out['routes'][path] = response.status_code
        for index, question in enumerate((
            'Quali requisiti rendono valido un contratto? Rispondi brevemente sulla base delle fonti disponibili.',
            'Alla data 2020-01-01, quale testo risulta disponibile per art. 1325 c.c.? Riporta solo la fonte e i limiti della verifica.',
            'Alla data 1800-01-01, puoi confermare il testo vigente di art. 1325 c.c.? Non sostituire una versione mancante con il testo attuale.',
        )):
            session = 'rfc034-final-' + str(index)
            reply = await asyncio.wait_for(client.run(http, client.body(session, question),
                client.refuse('Nessun documento aperto nel collaudo.')), timeout=180)
            out['runs'].append({'session': session, 'prompt': question, **dataclasses.asdict(reply)})
            (ROOT / 'results/api-smoke-final.json').write_text(json.dumps(out, ensure_ascii=False, indent=2))
            print(json.dumps({'session': session, 'status': reply.status_code, 'errors': reply.errors,
                              'seconds': reply.seconds}), flush=True)
    logs = [json.loads(line) for line in (ROOT / 'api-runs.jsonl').read_text().splitlines()]
    out['metrics'] = logs
    (ROOT / 'results/api-smoke-final.json').write_text(json.dumps(out, ensure_ascii=False, indent=2))
    assert all(r['status_code'] == 200 and not r['errors'] for r in out['runs'])
    assert all(status == 200 for status in out['routes'].values())

asyncio.run(main())
