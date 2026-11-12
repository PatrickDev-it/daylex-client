"""Four independent laboratory holders; the same-holder overload attempt remains immutable."""
import asyncio
import contextlib
import dataclasses
import io
import json
import sys
import time
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server import access, client
from paperagent_server.docsim import DocSim
LABEL = sys.argv[1] if len(sys.argv) > 1 else 'on'
assert LABEL in ('on', 'off', 'final', 'accepted')


async def main():
    output = R / ('results/load-four.json' if LABEL == 'on' else f'results/load-four-{LABEL}.json')
    if output.exists():
        raise RuntimeError('immutable result exists')
    previous = json.loads((R / 'results/operational.json').read_text())
    assert len(previous['load']) == 4 and len(previous['metrics']['off']) >= 3
    source = json.loads((R / 'results/blind-inputs.json').read_text())['cases']
    body = '\n\n'.join(c['source_text'] for c in source)[:60000]
    report = {'purpose': 'four_independent_holders_capacity_not_accuracy', 'gpu': [],
              'document': previous['document'], 'runs': []}
    assert len(body) == report['document']['chars']
    keys = []
    for i in range(4):
        holder = f'rfc035-load-{LABEL}-{i}'
        capture = io.StringIO()
        with contextlib.redirect_stdout(capture):
            assert access.main([str(R / 'keys.tsv'), 'add', holder]) == 0
        keys.append((holder, capture.getvalue().strip()))
    stopped = asyncio.Event()

    async def monitor():
        while not stopped.is_set():
            p = await asyncio.create_subprocess_exec('nvidia-smi',
                '--query-gpu=memory.used,memory.total,utilization.gpu', '--format=csv,noheader,nounits',
                stdout=asyncio.subprocess.PIPE)
            out, _ = await p.communicate()
            report['gpu'].append({'time': time.time(), 'values': out.decode().strip()})
            await asyncio.sleep(1)

    watcher = asyncio.create_task(monitor())
    async def one(i, holder, key):
        question = next(row['question'] for row in previous['load'] if row['i'] == i)
        sim = DocSim()
        sim.execute('create_document', {'title': 'Raccolta normativa pubblica per collaudo',
            'pages': [{'title': 'Testo pubblico', 'layout': 'standard',
                       'blocks': [{'type': 'paragraph', 'text': body}]}]})
        async with client.connect('http://127.0.0.1:8788', str(R / 'token.env')) as http:
            http.headers['Authorization'] = 'Bearer ' + key
            reply = await asyncio.wait_for(client.run(http, client.body(f'four-load-{LABEL}-{i}', question, sim.doc), sim.execute), 240)
        print(json.dumps({'i': i, 'status': reply.status_code, 'errors': reply.errors, 'seconds': reply.seconds}), flush=True)
        return {'i': i, 'holder': holder, 'question': question, **dataclasses.asdict(reply)}

    before = len((R / 'api-final-off.jsonl').read_text().splitlines())
    try:
        report['runs'] = await asyncio.gather(*(one(i, holder, key) for i, (holder, key) in enumerate(keys)))
        report['metrics'] = [json.loads(line) for line in (R / 'api-final-off.jsonl').read_text().splitlines()[before:]]
        report['passed_transport'] = all(r['status_code'] == 200 and not r['errors'] for r in report['runs'])
    except BaseException as exc:
        report['error'] = {'type': type(exc).__name__, 'message': str(exc)}
        raise
    finally:
        stopped.set()
        await watcher
        for holder, _ in keys:
            with contextlib.redirect_stdout(io.StringIO()):
                access.main([str(R / 'keys.tsv'), 'revoke', holder])
        report['temporary_keys_revoked'] = all(holder not in {row[1] for row in access.read(R / 'keys.tsv')}
                                                for holder, _ in keys)
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2))


asyncio.run(main())
