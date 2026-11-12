import json,sqlite3
from pathlib import Path
from paperagent_server.retrieval_runtime import Models,build
R=Path('/srv/paperagent/experiments/retrieval-20261105')
p=Path(json.loads((R/'results/history-generation.json').read_text())['path'])
index=R/'history-index';index.mkdir(exist_ok=True)
if not (index/'embedding-cache.sqlite').exists():
    with sqlite3.connect('file:/opt/paperagent/retrieval/index/embedding-cache.sqlite?mode=ro',uri=True) as src:
        with sqlite3.connect(index/'embedding-cache.sqlite') as dst: src.backup(dst)
build(Models(Path('/opt/paperagent/retrieval'),4),p,index)
