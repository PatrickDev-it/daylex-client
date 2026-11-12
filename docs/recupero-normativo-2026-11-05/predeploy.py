import json,hashlib,subprocess
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
changes=json.loads((R/'source-delta.json').read_text())
rows=[]
for row in changes:
    target=Path('/opt/paperagent/api')/row['path']
    current=hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None
    candidate=R/'source-v3'/row['path']
    rows.append({**row,'actual_before':current,'baseline_matches':current==row['before_sha256'],
                 'candidate_matches':hashlib.sha256(candidate.read_bytes()).hexdigest()==row['after_sha256']})
print(json.dumps(rows,indent=2))
(R/'results/predeploy.json').write_text(json.dumps(rows,indent=2))
