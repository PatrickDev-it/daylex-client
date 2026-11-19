import sqlite3, sys, json
p = sys.argv[1]
db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
print([r[0] for r in db.execute("select name from sqlite_master where type='table'")])
for r in db.execute("select id,name,pages,chars,card,added,removed from docs"):
    print(r[0], r[1], r[2], r[3], r[5], r[6]); c = json.loads(r[4]); print({k: c[k] for k in ('kind','court','rg','incipit','notes')}); print('amounts', c.get('amounts'), 'ndates', len(c.get('dates',[])))
print('notes keys', [r[0] for r in db.execute("select key from notes")])
print('pages', db.execute("select count(*), sum(length(text)), min(length(text)), max(length(text)) from pages").fetchone())
print('chunks', db.execute("select count(*) from chunks").fetchone())
