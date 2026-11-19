import sqlite3, sys, json
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
for k, data in db.execute("select key, data from notes"):
    print(k); print(json.dumps(json.loads(data), ensure_ascii=False, indent=0))
