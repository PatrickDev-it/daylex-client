import json
import sqlite3
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from paperagent_server.retrieval_runtime import Models, build

database = Path(json.loads((R / 'results/generation.json').read_text())['path'])
index = R / 'index'
index.mkdir(exist_ok=True)
if not (index / 'embedding-cache.sqlite').exists():
    previous = Path('/srv/paperagent/experiments/retrieval-20261105/history-index/embedding-cache.sqlite')
    with sqlite3.connect(f'file:{previous}?mode=ro', uri=True) as src:
        with sqlite3.connect(index / 'embedding-cache.sqlite') as dst:
            src.backup(dst)
build(Models(Path('/opt/paperagent/retrieval'), 4), database, index)
