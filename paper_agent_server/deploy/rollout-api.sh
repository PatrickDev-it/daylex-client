#!/usr/bin/env bash
# Replace only the API source package; retain the previous directory for a direct rollback.
set -euo pipefail

bundle=${1:?usage: rollout-api.sh /path/to/source.tar.gz}
root=/opt/paperagent/api
backup_root=/opt/paperagent/api-backups
stamp=$(date -u +%Y%m%dT%H%M%SZ)
stage="$root/paperagent_server.stage.$stamp"
backup="$backup_root/paperagent_server.$stamp"

test -s "$bundle"
# API_PORT: the port written once in common.env.
. /etc/paperagent/common.env
test -d "$root/paperagent_server"
mkdir -p "$backup_root" "$stage"
tar -xzf "$bundle" -C "$stage" paperagent_server
# Bundles containing files without directory entries inherit the caller's umask.
# An unreadable package makes Python fall back to a stale installed distribution.
chmod -R u=rwX,go=rX "$stage/paperagent_server"
"$root/venv/bin/python" -m compileall -q "$stage/paperagent_server"
expected_source=$("$root/venv/bin/python" - "$stage" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
from paperagent_server.app import SOURCE_SHA
print(SOURCE_SHA)
PY
)
# admin_dist is the admin console release: its one writer is the receiver
# (/usr/local/lib/daylex-admin-release), which points it into /opt/paperagent/admin-assets.
# The API bundle never owns it, so the published link moves across unchanged.
admin_link="$root/paperagent_server/admin_dist"
if test -L "$admin_link"; then
    rm -rf "$stage/paperagent_server/admin_dist"
    cp -P "$admin_link" "$stage/paperagent_server/admin_dist"
fi

rollback() {
    systemctl stop paperagent-api || true
    if test -d "$root/paperagent_server"; then
        mv "$root/paperagent_server" "$backup.failed"
    fi
    mv "$backup" "$root/paperagent_server"
    systemctl start paperagent-api
    echo "rollback restored $backup"
}

systemctl stop paperagent-api
mv "$root/paperagent_server" "$backup"
mv "$stage/paperagent_server" "$root/paperagent_server"
rmdir "$stage"
if ! systemctl start paperagent-api; then
    rollback
    exit 1
fi
healthy=false
for _ in $(seq 1 30); do
    if "$root/venv/bin/python" - "$expected_source" "$API_PORT" "$admin_link" <<'PY'
import json, os, sys, urllib.request
try:
    health = json.load(urllib.request.urlopen(f'http://127.0.0.1:{sys.argv[2]}/health', timeout=2))
    if not (health.get('ok') and health.get('source') == sys.argv[1]):
        sys.exit(1)
    # The admin console answers too: its login page, served from the carried link.
    if os.path.islink(sys.argv[3]):
        request = urllib.request.Request(f'http://127.0.0.1:{sys.argv[2]}/admin', headers={'Host': 'admin.daylex.it'})
        sys.exit(0 if urllib.request.urlopen(request, timeout=2).status == 200 else 1)
except (OSError, ValueError):
    sys.exit(1)
PY
    then
        healthy=true
        break
    fi
    sleep 1
done
if test "$healthy" != true; then
    rollback
    exit 1
fi
echo "API source installed; rollback directory: $backup"
