import json
import sqlite3
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
candidate = json.loads((R / 'results/generation.json').read_text())
baseline = Path('/opt/paperagent/legal/legal.sqlite')
checks = {}
with sqlite3.connect('file:' + str(baseline) + '?mode=ro', uri=True) as old, sqlite3.connect(
        'file:' + candidate['path'] + '?mode=ro', uri=True) as new:
    checks['sqlite_integrity'] = new.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    queries = {
        'acts': 'SELECT key,title,urn,kind,number,year,part,vigenza,source,main FROM acts',
        'articles': 'SELECT a.key,t.num,t.label,t.rubrica,t.text FROM articles t JOIN acts a ON a.id=t.act_id',
        'rulings': 'SELECT * FROM rulings', 'gaps': 'SELECT * FROM gaps',
        'history': 'SELECT id FROM legal_versions',
    }
    for name, query in queries.items():
        checks['preserved_' + name] = set(old.execute(query)) <= set(new.execute(query))
    counts = {table: new.execute('SELECT count(*) FROM ' + table).fetchone()[0]
              for table in ('acts', 'articles', 'rulings', 'legal_versions')}
    additions = [list(row) for row in new.execute('SELECT a.key,count(*) FROM articles t JOIN acts a ON a.id=t.act_id '
                 'WHERE a.key IN (?,?,?,?,?) GROUP BY a.key',
                 ('D.P.R. 600/1973', 'L. 287/1990', 'L. 24/2017', 'L. 218/1995', 'L. 203/1982'))]
report = {'checks': checks, 'counts': counts, 'additions': additions, 'passed': all(checks.values())}
(R / 'results/generation-integrity.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report))
assert report['passed']
