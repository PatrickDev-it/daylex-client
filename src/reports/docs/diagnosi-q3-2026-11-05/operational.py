"""Isolated Q3 capacity/integration checks; never releases the production hold."""
import asyncio
import dataclasses
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from deploy import q8_lab as lab
from paperagent_server import client
from paperagent_server.config import deploy_env, read_env_file
from paperagent_server.docsim import DocSim

lab.configure(R, 'paperagent-diagnosis')


def start_api(mode):
    env = deploy_env()
    env.update(read_env_file(R / 'token.env'))
    env.update(LLM_PORT='8082', API_PORT='8788', RUN_LOG=str(R / f'api-final-{mode}.jsonl'),
               FASCICOLI_DIR=str(R / 'fascicoli'), ACCESS_KEYS=str(R / 'keys.tsv'),
               LEGAL_QUERY_PLANNING='on', SEMANTIC_AUDIT_MODE=mode,
               PAPERAGENT_RETRIEVAL_URL='http://127.0.0.1:8088',
               LEGAL_DB=json.loads((R / 'results/generation.json').read_text())['path'])
    if env.get('CAPABILITY_LLM_URL'):
        env['CAPABILITY_LLM_URL'] = 'http://127.0.0.1:8082'
    path = R / 'api-final.env'
    path.write_text(''.join(f'{k}={v}\n' for k, v in env.items()))
    path.chmod(0o600)
    lab.unit(lab.name('api'), [lab.PYTHON, '-m', 'uvicorn', 'paperagent_server.app:app',
             '--host', '127.0.0.1', '--port', '8788', '--no-access-log'], memory='8G', props=(
             'EnvironmentFile=' + str(path), 'WorkingDirectory=' + str(R / 'candidate'),
             'Requires=' + lab.name('guard') + '.service'))
    return lab.wait_health(8788)


async def check():
    output = R / 'results/operational.json'
    if output.exists():
        raise RuntimeError('immutable operational result exists')
    report = {'purpose': 'capacity_and_integration_not_legal_gold', 'gpu': [], 'smoke': [], 'load': []}
    stopped = asyncio.Event()

    async def gpu():
        while not stopped.is_set():
            process = await asyncio.create_subprocess_exec('nvidia-smi',
                '--query-gpu=memory.used,memory.total,utilization.gpu', '--format=csv,noheader,nounits',
                stdout=asyncio.subprocess.PIPE)
            stdout, _ = await process.communicate()
            report['gpu'].append({'time': time.time(), 'values': stdout.decode().strip()})
            await asyncio.sleep(1)

    monitor = asyncio.create_task(gpu())
    try:
        report['health_shadow'] = await asyncio.to_thread(start_api, 'shadow')
        # Same three public questions as the first integration run, new artifact and final code.
        questions = [r['question'] for r in json.loads((R / 'results/api-smoke.json').read_text())['runs']]
        async with client.connect('http://127.0.0.1:8788', str(R / 'token.env')) as http:
            report['routes'] = {p: (await http.get(p)).status_code for p in ('/v1/tools', '/v1/schema')}
            for i, question in enumerate(questions):
                reply = await asyncio.wait_for(client.run(http, client.body(f'final-smoke-{i}', question),
                                               client.refuse('Nessun documento aperto.')), 180)
                report['smoke'].append({'question': question, **dataclasses.asdict(reply)})
                print(json.dumps({'phase': 'smoke', 'n': i+1, 'errors': reply.errors, 'seconds': reply.seconds}), flush=True)
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        report['health_off'] = await asyncio.to_thread(start_api, 'off')
        sources = json.loads((R / 'results/blind-inputs.json').read_text())['cases']
        # Public normative text only, explicitly a capacity fixture, never client facts.
        body = '\n\n'.join(c['source_text'] for c in sources)[:60000]
        report['document'] = {'chars': len(body), 'sha256': hashlib.sha256(body.encode()).hexdigest(),
                              'origin': 'public_normative_capacity_fixture_not_client_file'}
        prompts = (
            'Quale disposizione del codice civile definisce la locazione? Indica il riferimento in due frasi, senza modificare il documento.',
            'Quale disposizione della legge 24/2017 tratta la responsabilità della struttura sanitaria? Indica il riferimento in due frasi, senza modificare il documento.',
            'Alla data 2020-01-01 quale fonte è disponibile per art. 1325 c.c.? Rispondi brevemente, senza modificare il documento.',
            'Alla data 1800-01-01 quale testo vigente risulta disponibile per art. 1325 c.c.? Non sostituirlo con quello corrente. Non modificare il documento.',
        )
        async with client.connect('http://127.0.0.1:8788', str(R / 'token.env')) as http:
            async def one(i, question):
                sim = DocSim()
                sim.execute('create_document', {'title': 'Raccolta normativa pubblica per collaudo',
                    'pages': [{'title': 'Testo pubblico', 'layout': 'standard',
                               'blocks': [{'type': 'paragraph', 'text': body}]}]})
                reply = await asyncio.wait_for(client.run(http, client.body(f'final-load-{i}', question, sim.doc), sim.execute), 240)
                row = {'i': i, 'question': question, **dataclasses.asdict(reply)}
                print(json.dumps({'phase': 'load', 'n': i+1, 'errors': reply.errors, 'seconds': reply.seconds}), flush=True)
                return row
            report['load'] = await asyncio.gather(*(one(i, q) for i, q in enumerate(prompts)))
        report['metrics'] = {mode: [json.loads(line) for line in (R / f'api-final-{mode}.jsonl').read_text().splitlines()]
                             for mode in ('shadow', 'off')}
        report['passed_transport'] = all(r['status_code'] == 200 and not r['errors'] for r in report['smoke'] + report['load'])
        report['passed_routes'] = all(s == 200 for s in report['routes'].values())
    except BaseException as exc:
        report['error'] = {'type': type(exc).__name__, 'message': str(exc)}
        raise
    finally:
        stopped.set()
        await monitor
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    assert (R / 'results/blind/guided-summary.json').exists()
    assert not lab.active('paperagent-diagnosis-blind')
    assert not lab.active('paperagent-diagnosis-audited')
    try:
        lab.model(lab.BASELINE, 999, 4, 32768)
        asyncio.run(check())
    except BaseException:
        lab.stop(lab.name('guard'))
        raise
