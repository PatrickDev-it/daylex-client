#!/usr/bin/env bash
set -euo pipefail
set -a
. /etc/paperagent/common.env
. /etc/paperagent/api.env
. /etc/paperagent/admin.env
. /etc/paperagent/admin-runtime.env
set +a
base="http://127.0.0.1:${API_PORT}"
host=(-H "Host: ${ADMIN_HOST:-127.0.0.1}")

case "${1:-status}" in
  on)  body=$(python3 -c 'import json,sys; print(json.dumps({"enabled": True, "message": sys.argv[1]}))' "${2:?message}") ;;
  off) body='{"enabled": false, "message": ""}' ;;
  status) curl -fsS -m 10 "$base/v1/client/status"; echo; exit 0 ;;
  *) echo "usage: $0 on MESSAGE | off | status" >&2; exit 2 ;;
esac

curl -fsS -m 10 -X PUT "$base/v1/admin/maintenance" "${host[@]}" \
  -H "Authorization: Bearer ${ADMIN_TOKEN}" -H "Content-Type: application/json" -d "$body" >/dev/null
curl -fsS -m 10 "$base/v1/client/status"; echo
