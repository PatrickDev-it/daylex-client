import sqlite3, sys, json
p = sys.argv[1]
db = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
cols = [r[1] for r in db.execute("PRAGMA table_info(docs)")]
print(cols)
for r in db.execute("select * from docs"):
    d = dict(zip(cols, r)); c = json.loads(d['card']); print(d['id'], d['name'], d['pages'], d['chars']); print({k: c.get(k) for k in ('kind','court','incipit')})
print('notes', [(r[0], len(r[1])) for r in db.execute("select key, data from notes")])
for k, data in db.execute("select key, data from notes"):
    m = json.loads(data); print(k, {x: len(v) for x, v in m.items()})
if len(sys.argv) > 2:
    out = {}
    for doc, page, text in db.execute("select doc_id, page, text from pages order by page"):
        out[page] = text
    json.dump(out, open(sys.argv[2], 'w'), ensure_ascii=False)
    print('dumped', len(out))
