import json
import sys

lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
calls = []
for line in lines:
    if line.startswith("PROPS: ") and '"resultKind": "tool_call"' in line:
        try:
            calls.append(json.loads(line[7:]))
        except ValueError as e:
            print("unparsable", e)
calls.reverse()  # oldest first
create = next(c for c in calls if c["resultData"]["tool"] == "create_document")
pages = create["resultData"]["args"]["pages"]
state = {(i, j): b.get("text") for i, p in enumerate(pages, 1) for j, b in enumerate(p["blocks"], 1)}
for c in calls:
    d = c["resultData"]
    if d["tool"] != "update_block":
        continue
    key = (d["args"]["page"], d["args"]["block"])
    new = d["args"]["content"].get("text")
    print(c["id"], key, "IDENTICAL" if state.get(key) == new else "changed", d["detail"])
    state[key] = new
