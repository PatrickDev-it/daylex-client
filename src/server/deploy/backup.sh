#!/usr/bin/env bash
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }
set -a
while read -r entry; do
  file="${entry%% (*}"
  if [[ -r "$file" ]]; then
    . "$file"
  fi
done < <(systemctl show paperagent-api --property=EnvironmentFiles --value)
set +a

api_dir=$(systemctl show paperagent-api --property=WorkingDirectory --value)
[[ -n "$api_dir" ]] || { echo "paperagent-api has no WorkingDirectory" >&2; exit 1; }
cd "$api_dir"

exec nice -n 19 ionice -c3 /opt/paperagent/api/venv/bin/python -m paperagent_server.backup "$@"
