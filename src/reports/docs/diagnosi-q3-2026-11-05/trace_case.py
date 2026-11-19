import asyncio
import dataclasses
import json
import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from deploy import q8_lab as lab
from paperagent_server import client
from paperagent_server.docsim import DocSim
lab.configure(R, 'paperagent-diagnosis')
assert (R / 'results/load-four-off.json').exists() and not lab.active('paperagent-diagnosis-control')
lab.unit(lab.name('api'), [lab.PYTHON, str(R / 'observed_app.py')], memory='8G', props=(
    'EnvironmentFile=' + str(R / 'api-final.env'), 'WorkingDirectory=' + str(R / 'candidate'),
    'Requires=' + lab.name('guard') + '.service'))
lab.wait_health(8788)


async def main():
    target = R / 'results/trace-case.json'
    assert not target.exists()
    cases = json.loads((R / 'results/blind-inputs.json').read_text())['cases']
    text = '\n\n'.join(c['source_text'] for c in cases)[:60000]
    previous = json.loads((R / 'results/load-four.json').read_text())['runs']
    question = next(r['question'] for r in previous if r['i'] == 2)
    sim = DocSim()
    sim.execute('create_document', {'title': 'Raccolta normativa pubblica per collaudo',
        'pages': [{'title': 'Testo pubblico', 'layout': 'standard',
                   'blocks': [{'type': 'paragraph', 'text': text}]}]})
    async with client.connect('http://127.0.0.1:8788', str(R / 'token.env')) as http:
        reply = await asyncio.wait_for(client.run(http, client.body('trace-historical', question, sim.doc), sim.execute), 180)
    target.write_text(json.dumps(dataclasses.asdict(reply), ensure_ascii=False, indent=2))
    print(json.dumps({'errors': reply.errors, 'seconds': reply.seconds}), flush=True)


asyncio.run(main())
