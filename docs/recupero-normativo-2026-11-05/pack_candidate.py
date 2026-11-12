from pathlib import Path
import tarfile
root=Path(__file__).resolve().parents[2]/'paper_agent_server'
out=Path(__file__).with_name('source-candidate.tar.gz')
with tarfile.open(out,'w:gz') as tf:
 for folder in ('paperagent_server','tests','evals','deploy'):
  for p in sorted((root/folder).rglob('*.py')):
   if 'out' not in p.relative_to(root).parts and '__pycache__' not in p.parts:
    tf.add(p,arcname=p.relative_to(root))
 for p in sorted((root/'evals/fixtures/caucus-v2.3').glob('*')):
  if p.is_file(): tf.add(p,arcname=p.relative_to(root))
 tf.add(root/'pyproject.toml',arcname='pyproject.toml')
print(out, out.stat().st_size)
