import json,hashlib,tarfile
from pathlib import Path
R=Path(__file__).resolve().parent
P=R.parents[1]/'paper_agent_server'
with tarfile.open(R/'source-before.tar.gz') as archive:
    old={m.name:archive.extractfile(m).read() for m in archive if m.isfile() and m.name.startswith('paperagent_server/')}
changes=[]
for p in sorted((P/'paperagent_server').rglob('*.py')):
    rel=p.relative_to(P).as_posix(); data=p.read_bytes()
    if old.get(rel)!=data:
        changes.append({'path':rel,'before_sha256':hashlib.sha256(old[rel]).hexdigest() if rel in old else None,
                        'after_sha256':hashlib.sha256(data).hexdigest()})
(R/'source-delta.json').write_text(json.dumps(changes,indent=2))
print(json.dumps(changes,indent=2))
