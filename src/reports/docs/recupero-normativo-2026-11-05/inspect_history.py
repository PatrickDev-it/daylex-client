import json, sqlite3
from pathlib import Path
from collections import Counter
root=Path('/srv/paperagent/experiments/retrieval-20261105')
db=sqlite3.connect(root/'history/jobs.sqlite'); db.row_factory=sqlite3.Row
rows=[dict(r) for r in db.execute('SELECT * FROM jobs')]
print(json.dumps({'counts':dict(Counter(r['status'] for r in rows)), 'errors':[{'id':r['id'],'spec':json.loads(r['spec']),'error':r['error']} for r in rows if r['status']!='ready']},ensure_ascii=False))
