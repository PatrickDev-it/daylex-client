"""Authenticated public end-to-end verification using one public legal question only."""
import asyncio
import dataclasses
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path('/srv/paperagent/operations/production-20261105')
sys.path.insert(0, '/opt/paperagent/api')
from paperagent_server import client
from paperagent_server.config import deploy_env


async def main():
    output = ROOT / 'verification.json'
    if output.exists():
        raise RuntimeError('immutable production verification exists')
    session = 'production-verification-20261105'
    question = ('Alla data 2020-01-01 quale fonte è disponibile per art. 1325 c.c.? '
                'Rispondi in poche frasi indicando il riferimento e la data della versione, '
                'senza creare o modificare documenti e senza certificare applicabilità al caso.')
    report = {'time': time.time(), 'question': question}
    async with client.connect('https://api.daylex.it') as http:
        reply = await asyncio.wait_for(client.run(http, client.body(session, question),
            client.refuse('Questa verifica non autorizza modifiche a documenti.')), 180)
        report['reply'] = dataclasses.asdict(reply)
        report['routes_after'] = {path: (await http.get(path)).status_code for path in ('/v1/tools', '/v1/schema')}
    env = deploy_env()
    report['features'] = {key: env.get(key) for key in ('LEGAL_QUERY_PLANNING', 'SEMANTIC_AUDIT_MODE')}
    report['services'] = {name: subprocess.check_output(['systemctl', 'show', name,
        '-p', 'ActiveState', '-p', 'SubState', '-p', 'UnitFileState', '-p', 'NRestarts'], text=True).splitlines()
        for name in ('paperagent-api', 'paperagent-llm', 'paperagent-retrieval')}
    report['hold_absent'] = not Path('/etc/paperagent/production-hold.json').exists()
    log = env.get('RUN_LOG')
    if log and Path(log).is_file():
        report['metrics'] = [row for line in Path(log).read_text().splitlines()
                             if (row := json.loads(line)).get('session') == session]
    report['gpu'] = subprocess.check_output(['nvidia-smi', '--query-gpu=memory.used,memory.total,utilization.gpu',
                                             '--format=csv,noheader,nounits'], text=True).strip()
    report['passed'] = (reply.status_code == 200 and not reply.errors and bool(reply.text)
                        and report['hold_absent'] and all(status == 200 for status in report['routes_after'].values())
                        and report['features'] == {'LEGAL_QUERY_PLANNING': 'on', 'SEMANTIC_AUDIT_MODE': 'off'})
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({'passed': report['passed'], 'seconds': reply.seconds, 'first_event': reply.first_event,
                      'errors': reply.errors, 'reply': reply.text, 'metrics': report.get('metrics'), 'gpu': report['gpu']}, ensure_ascii=False))
    assert report['passed']


asyncio.run(main())
