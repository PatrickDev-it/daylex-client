import sqlite3,json
with sqlite3.connect('file:/opt/paperagent/legal/legal.sqlite?mode=ro',uri=True) as db:
 print(json.dumps(list(db.execute('SELECT key,urn FROM acts ORDER BY key')),ensure_ascii=False))
