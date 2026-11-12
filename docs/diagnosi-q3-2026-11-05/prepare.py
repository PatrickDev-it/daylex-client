from pathlib import Path
import tarfile

ROOT = Path(__file__).resolve().parents[2] / 'paper_agent_server'
OUT = Path(__file__).with_name('source-before.tar.gz')
if OUT.exists():
    raise RuntimeError('immutable snapshot exists')
with tarfile.open(OUT, 'w:gz') as archive:
    for folder in ('paperagent_server', 'tests', 'evals', 'deploy'):
        for path in sorted((ROOT / folder).rglob('*.py')):
            if 'out' not in path.relative_to(ROOT).parts and '__pycache__' not in path.parts:
                archive.add(path, arcname=path.relative_to(ROOT))
    for path in (ROOT / 'evals/fixtures/caucus-v2.3').glob('*'):
        if path.is_file():
            archive.add(path, arcname=path.relative_to(ROOT))
    archive.add(ROOT / 'pyproject.toml', arcname='pyproject.toml')
print(OUT)
