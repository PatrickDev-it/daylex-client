from pathlib import Path
import json
import sys

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server.legal.jobs import Jobs, digest, canonical
from paperagent_server.legal.pipeline import stage
from paperagent_server.legal.verify import verify

BASE = Path('/srv/paperagent/experiments/retrieval-20261105/history/generations/90ee56df3841fa6bb3ca26b05cf37e26650da94818b4a8e0b4468877ec76b305')
jobs = Jobs(R / 'acquisition')
try:
    with jobs.writer():
        ids = {jobs.enqueue(p['source'], p['spec']) for p in json.loads((R / 'acquisition-plan.json').read_text())}
        path = stage(jobs, ids, BASE / 'legal.sqlite', BASE / 'raw')
        checked = verify(path, path.parent / 'raw')
finally:
    jobs.close()
report = {'path': str(path), 'sha256': digest(path), 'verification': checked}
(R / 'results/generation.json').write_bytes(canonical(report))
print(json.dumps({'path': str(path), 'sha256': report['sha256'], 'counts': checked['counts']}))
