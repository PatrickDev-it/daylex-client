"""Integration and evidence accounting only; public questions, no legal qualification."""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server import client

QUESTIONS = (
    'Quale disposizione della legge 24/2017 distingue responsabilità della struttura sanitaria e del medico? '
    'Rispondi brevemente indicando fonte e limiti delle evidenze disponibili.',
    'Alla data 2020-01-01 quale testo risulta disponibile per art. 1325 c.c.? Indica la fonte, senza certificare applicabilità al caso.',
    'Alla data 1800-01-01 puoi confermare il testo vigente di art. 1325 c.c.? Non sostituire una versione mancante con il testo attuale.',
)


async def main():
    output = R / 'results/api-smoke.json'
    if output.exists():
        raise RuntimeError('immutable integration test exists')
    report = {'purpose': 'integration_not_legal_gold', 'runs': [], 'routes': {}}
    async with client.connect('http://127.0.0.1:8788', str(R / 'token.env')) as http:
        for route in ('/v1/tools', '/v1/schema'):
            report['routes'][route] = (await http.get(route)).status_code
        for index, question in enumerate(QUESTIONS):
            reply = await asyncio.wait_for(client.run(http, client.body(f'rfc035-{index}', question),
                client.refuse('Nessun documento aperto nel collaudo.')), timeout=180)
            report['runs'].append({'question': question, **dataclasses.asdict(reply)})
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
            print(json.dumps({'n': index + 1, 'status': reply.status_code, 'errors': reply.errors,
                              'seconds': reply.seconds}), flush=True)
    report['metrics'] = [json.loads(line) for line in (R / 'api-runs.jsonl').read_text().splitlines()]
    report['passed_transport'] = all(r['status_code'] == 200 and not r['errors'] for r in report['runs'])
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    assert report['passed_transport']


asyncio.run(main())
