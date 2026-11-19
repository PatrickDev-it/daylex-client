import asyncio
import json
import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from evals.guided_qualification import main
raw = json.loads((R / 'results/blind-inputs.json').read_text())
assert len(raw['cases']) == 96 and not raw['gaps']
dataset = [{k: c[k] for k in ('id', 'axis', 'domain', 'question', 'expected')} for c in raw['cases']]
db = Path(json.loads((R / 'results/generation.json').read_text())['path'])
asyncio.run(main(R / 'results/blind', db=db, endpoint='http://127.0.0.1:8088', dataset=dataset))
