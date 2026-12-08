#!/usr/bin/env bash
# Manually switch the personal planner. Its login and socket are independent of local inference.
set -euo pipefail
[[ $(id -u) == 0 ]] || { echo "Run as root." >&2; exit 1; }
. /etc/daylex/common.env
profile=/etc/daylex/owner-planner.env
socket=daylex-planner.socket
runtime=/opt/daylex/api/venv/bin/python
health() { curl -fsS --max-time 3 "http://127.0.0.1:${API_PORT}/health"; }
mode() { health | "$runtime" -c 'import json,sys; h=json.load(sys.stdin); sys.exit(1) if not h["ok"] else print(h["plannerProvider"])'; }
case "${1:-status}" in
  status) mode; exit ;;
  enable) target=claude ;;
  disable) target=local ;;
  *) echo "Usage: daylex-personal-planner [status|enable|disable]" >&2; exit 2 ;;
esac
exec 9>/run/daylex-personal-planner-switch.lock
flock -n 9 || { echo "A planner switch is in progress." >&2; exit 1; }
current=$(mode)
if [[ "$target" == local && "$current" == local ]]; then
  systemctl disable --now "$socket"
  exit
fi
[[ "$current" == local || "$current" == claude ]] || { echo "A different planner is configured." >&2; exit 1; }
if [[ "$target" == claude ]]; then
  # Both IPv4 and IPv6 must be confined on the private API before enabling an external planner.
  deny=$(systemctl show daylex-api -p IPAddressDeny --value)
  [[ "$deny" == *'0.0.0.0/0'* && "$deny" == *'::/0'* ]] || { echo "Missing private API network filter." >&2; exit 1; }
  allow=$(systemctl show daylex-api -p IPAddressAllow --value)
  "$runtime" -c 'import ipaddress,sys; a=sys.argv[1].split(); sys.exit(not a or not all(ipaddress.ip_network(n).is_loopback for n in a))' "$allow"
  owner_cli=(runuser -u daylex-planner -- env HOME=/var/lib/daylex-planner /opt/daylex/bin/planner-claude)
  if ! "${owner_cli[@]}" auth status --json | "$runtime" -c 'import json,sys; sys.exit(json.load(sys.stdin).get("loggedIn") is not True)'; then
    [[ -t 0 ]] || { echo "Open an interactive terminal to sign in." >&2; exit 1; }
    "${owner_cli[@]}" auth login --claudeai
  fi
fi
backup=$(mktemp)
candidate=$(mktemp /etc/daylex/.planner-mode.XXXXXX)
had_profile=false
if [[ -e "$profile" ]]; then cp -- "$profile" "$backup"; had_profile=true; fi
was_enabled=$(systemctl is-enabled "$socket" || true)
was_active=$(systemctl is-active "$socket" || true)
changed=false
finish() {
  rc=$?
  trap - EXIT
  if (( rc )); then
    if [[ "$changed" == true ]]; then
      if [[ "$had_profile" == true ]]; then install -m600 "$backup" "$profile"; else rm -f -- "$profile"; fi
      systemctl restart daylex-api || true
    fi
    if [[ "$was_enabled" == enabled ]]; then systemctl enable "$socket" || true; else systemctl disable "$socket" || true; fi
    if [[ "$was_active" == active ]]; then systemctl start "$socket" || true; else systemctl stop "$socket" || true; fi
  fi
  rm -f -- "$backup" "$candidate"
  exit "$rc"
}
trap finish EXIT
if [[ "$target" == claude ]]; then
  systemctl start "$socket"
  # Exercise the actual worker using only closed vocabulary before changing the API's active mode.
  (cd /opt/daylex/api && "$runtime" - <<'PY'
import asyncio
from functools import partial
from bounded_planner import Language, Planner
from daylex_server.agent.orchestration import mirror
from daylex_server.agent.public_task import PLANNER_BUDGET, Action, Goal

send = partial(mirror, "/run/daylex-planner.sock", "", None)
planner = Planner(Goal, Action, Action.DELIVER, Language.ITALIAN, deadline=PLANNER_BUDGET)
asyncio.run(planner.plan([Goal.SUMMARIZE], send, available=[Action.DELIVER]))
PY
  )
fi
health | "$runtime" -c 'import json,sys; h=json.load(sys.stdin); sys.exit(not h["ok"] or h["activeRuns"] != 0)' || { echo "API busy or unavailable." >&2; exit 1; }
awk '!/^(PLANNER_PROVIDER|WEB_SEARCH_PROVIDER|CAPTURE_PROMPTS)=/' "$backup" > "$candidate"
grep -q '^PLANNER_OWNER_DEVICE=' "$candidate" || echo 'PLANNER_OWNER_DEVICE=host-only' >> "$candidate"
printf 'PLANNER_PROVIDER=%s\nWEB_SEARCH_PROVIDER=off\nCAPTURE_PROMPTS=off\n' "$target" >> "$candidate"
changed=true
mv -fT -- "$candidate" "$profile"
systemctl restart daylex-api
for _ in {1..30}; do
  if [[ $(mode 2>/dev/null || true) == "$target" ]]; then
    if [[ "$target" == claude ]]; then systemctl enable "$socket"; else systemctl disable --now "$socket"; fi
    echo "Daylex planner: $target"
    exit 0
  fi
  sleep 1
done
echo "Planner switch failed verification." >&2
exit 1
