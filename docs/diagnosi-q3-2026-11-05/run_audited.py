import asyncio
import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from evals.guided_qualification import main
dataset = json.loads((R / 'results/audited-inputs-v2.json').read_text())['cases']
dataset = [{k: c[k] for k in ('id', 'axis', 'domain', 'question', 'expected')} for c in dataset]
db = Path(json.loads((R / 'results/generation.json').read_text())['path'])
asyncio.run(main(R / 'results/audited-v2', db=db, endpoint='http://127.0.0.1:8088', dataset=dataset))
