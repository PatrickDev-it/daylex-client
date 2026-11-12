#!/usr/bin/env bash
# Publish a verified immutable generation; restore the old manifest/index if activation fails.
set -euo pipefail
state=${1:?usage: rollout-legal.sh STATE GENERATION}
generation=${2:?generation digest required}
root=/opt/paperagent/api
target=/opt/paperagent/legal/legal.sqlite
python=$root/venv/bin/python
export PYTHONPATH=$root
# API_PORT: the port written once in common.env.
. /etc/paperagent/common.env

previous=$($python - "$target" <<'PY'
import sys, sqlite3
from pathlib import Path
from paperagent_server.legal.jobs import digest
p=Path(sys.argv[1])
with sqlite3.connect(f'file:{p}?mode=ro',uri=True) as db:
    row=db.execute("SELECT value FROM meta WHERE key='release_id'").fetchone()
print(row[0] if row else digest(p))
PY
)
test -s "$state/generations/$previous/legal.sqlite"
test -s "$state/generations/$generation/legal.sqlite"
# Validate while the current API is still serving. Neither validation can change its original bytes.
$python - "$state" "$generation" "$previous" <<'PY'
import sys
from pathlib import Path
from paperagent_server.legal.verify import verify
for generation in sys.argv[2:]:
    root=Path(sys.argv[1])/'generations'/generation
    result=verify(root/'legal.sqlite',root/'raw')
    print(generation,result['counts'])
PY

restore() {
    trap - ERR
    systemctl stop paperagent-api || true
    $python -m paperagent_server.legal.pipeline publish --state "$state" --generation "$previous" --out "$target"
    systemctl start paperagent-api
    echo "legal corpus rollback: $previous" >&2
    exit 1
}
trap restore ERR
systemctl stop paperagent-api
$python -m paperagent_server.legal.pipeline publish --state "$state" --generation "$generation" --out "$target"
systemctl start paperagent-api
$python - "$target" "$generation" "$API_PORT" <<'PY'
import json, sqlite3, sys, time, urllib.request
from paperagent_server.legal.library import Library
for _ in range(30):
    try:
        health=json.load(urllib.request.urlopen(f'http://127.0.0.1:{sys.argv[3]}/health',timeout=2))
        if health.get('ok'):
            break
    except (OSError,ValueError):
        pass
    time.sleep(1)
else:
    raise SystemExit('API failed corpus activation')
library=Library(sys.argv[1])
assert library.stats()['release_id']==sys.argv[2]
assert library.article('GDPR','6') and library.article('D.Lgs. 286/1998','13')
print(json.dumps({'health':health,'release_id':sys.argv[2],'lookup':'ok'}))
PY
trap - ERR
echo "legal corpus activated: $generation; rollback generation: $previous"
