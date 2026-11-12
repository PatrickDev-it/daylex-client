import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server.legal.acquisition import specification
from paperagent_server.legal.catalog import ACQUISITIONS
from paperagent_server.legal.jobs import canonical

missing = {'D.P.R. 600/1973', 'L. 287/1990', 'L. 24/2017', 'L. 218/1995', 'L. 203/1982'}
plan = [{'source': a.source, 'spec': specification(a, '2026-11-05')} for a in ACQUISITIONS if a.key in missing]
assert len(plan) == 5
path = R / 'acquisition-plan.json'
data = canonical(plan)
if path.exists() and path.read_bytes() != data:
    raise RuntimeError('immutable plan differs')
path.write_bytes(data)
print(json.dumps(plan))
