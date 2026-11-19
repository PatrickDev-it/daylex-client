#!/usr/bin/env bash
# The host's data saved and checked: the operations database, the case files, the run log and /etc/paperagent, in one
# archive under BACKUP_DIR (root only, kept BACKUP_KEEP_DAYS days). Installed as /opt/paperagent/bin/backup; run every
# day by paperagent-backup.timer, and by hand through "sudo daylex backup ...".
#   backup create            a new archive, then the rotation
#   backup verify [NAME]     the newest archive (or NAME) restored in a new folder and checked, then removed
#   backup latest [NAME]     its name, size and sha256
# The work is paperagent_server/backup.py: it prints counts, sizes and hashes, never a file name.
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }
# What the API reads, from the files its unit names: OPERATIONS_DB is in desktop.env in deploy/ and in
# admin-runtime.env on the host, and the backup must save the database the API opens. Each line: "FILE (ignore_errors=no)".
set -a
while read -r entry; do
  file="${entry%% (*}"
  if [[ -r "$file" ]]; then
    # shellcheck source=/dev/null
    . "$file"
  fi
done < <(systemctl show paperagent-api --property=EnvironmentFiles --value)
set +a

# The code the API runs, from the unit's own WorkingDirectory: rollout-api.sh replaces only the source there, so the
# copy install.sh put in the venv lags behind it (on 2026-11-16 it had no backup module at all).
api_dir=$(systemctl show paperagent-api --property=WorkingDirectory --value)
[[ -n "$api_dir" ]] || { echo "paperagent-api has no WorkingDirectory" >&2; exit 1; }
cd "$api_dir"

# The host is shared: the lowest CPU and disk priority, whoever started it.
exec nice -n 19 ionice -c3 /opt/paperagent/api/venv/bin/python -m paperagent_server.backup "$@"
