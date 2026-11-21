#!/usr/bin/env bash
set -euo pipefail

[[ "$(id -u)" == 0 ]] || { echo "run as root" >&2; exit 1; }
set -a
. /etc/daylex/common.env
. /etc/daylex/api.env
. /etc/daylex/priority.env
set +a

public_status() {
  [[ -n "${PUBLIC_HOST:-}" ]] || { echo "public address: none (PUBLIC_HOST empty)"; return; }
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "https://${PUBLIC_HOST}/v1/tools" || true)"
  case "$code" in
    401) echo "public address: https://${PUBLIC_HOST} answers, Daylex on" ;;
    503) echo "public address: https://${PUBLIC_HOST} answers, Daylex off" ;;
    *) echo "public address: https://${PUBLIC_HOST} NOT reachable (http ${code}): DNS, certificate, ports 80/443, caddy" ;;
  esac
}

wait_healthy() {
  local url=$1 seconds=$2
  for _ in $(seq 1 "$seconds"); do
    curl --fail --silent --max-time 2 "$url" | grep -q "$3" && return 0
    sleep 1
  done
  echo "not healthy after ${seconds}s: $url" >&2
  return 1
}

priority_log() { journalctl -u daylex-priority --since "$1" -o cat --no-pager; }

case "${1:-}" in
  on)
    since="$(date '+%Y-%m-%d %H:%M:%S')"
    if ! systemctl start daylex-llm; then
      priority_log "$since" | tail -20 >&2
      exit 1
    fi
    priority_log "$since" | grep -E '^(pause|evict|kill|warning):' || echo "the GPU was already free"
    wait_healthy "http://127.0.0.1:${LLM_PORT}/health" 300 '"status":"ok"'
    systemctl start daylex-api
    wait_healthy "http://127.0.0.1:${API_PORT}/health" 60 '"ok":true'
    echo "DAYLEX=on"
    ;;
  off)
    if pgrep -f "[e]vals\." >/dev/null \
        || curl -fs --max-time 2 "http://127.0.0.1:${API_PORT}/health" | grep -q '"activeRuns":[1-9]'; then
      [[ "${2:-}" == --force ]] || { echo "runs or evals in progress: retry later, or --force" >&2; exit 1; }
    fi
    systemctl stop daylex-api daylex-llm
    systemctl stop daylex-priority
    echo "DAYLEX=off"
    ;;
  status)
    for unit in daylex-api daylex-llm daylex-priority; do
      printf '%-20s %-9s at boot: %s\n' "$unit" "$(systemctl is-active "$unit" || true)" \
        "$(systemctl is-enabled "$unit" 2>/dev/null || true)"
    done
    runs="$(curl -fs --max-time 2 "http://127.0.0.1:${API_PORT}/health" | grep -o '"activeRuns":[0-9]*' || true)"
    echo "active runs: ${runs#*:}"
    /opt/daylex/bin/gpu-priority status
    public_status
    for p in windows macos; do
      if [[ -s "${UPDATES_DIR}/${p}.json" ]]; then
        python3 -c 'import json, sys; r = json.loads(json.load(open(sys.argv[1]))["payload"]); print("app {platform}: {version}+{build} published {published}".format(**r))' "${UPDATES_DIR}/${p}.json"
      else
        echo "app ${p}: none published"
      fi
    done
    ;;
  key)
    shift
    # The code the API runs, not the copy pip left in the venv at the first install.
    PYTHONPATH=/opt/daylex/api exec /opt/daylex/api/venv/bin/python -m daylex_server.access "$ACCESS_KEYS" "$@"
    ;;
  publish)
    [[ $# == 3 && "$2" =~ ^(windows|macos)$ && -d "$3" ]] || { echo "usage: daylex publish windows|macos DIR" >&2; exit 2; }
    python3 - "$2" "$3" "$UPDATES_DIR" <<'PY'
import hashlib, json, os, shutil, sys
from pathlib import Path

platform, src, dest = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
manifest = (src / f"{platform}.json").read_text(encoding="utf-8")
release = json.loads(json.loads(manifest)["payload"])
name = release["file"]
if release["platform"] != platform or Path(name).name != name or not name.endswith(".zip"):
    sys.exit(f"the manifest is not a {platform} release: {release['platform']} {name}")
archive = src / name
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
if digest != release["sha256"] or archive.stat().st_size != release["size"]:
    sys.exit(f"{name} does not match its manifest (sha256 {digest})")
current = dest / f"{platform}.json"
previous = json.loads(json.loads(current.read_text(encoding="utf-8"))["payload"]) if current.exists() else None
if previous and previous["build"] == release["build"] and previous["sha256"] == release["sha256"]:
    print(f"PUBLISHED={platform} {release['version']}+{release['build']} (already)")
    sys.exit(0)
if previous and previous["build"] >= release["build"]:
    sys.exit(f"build {release['build']} is not newer than the published {previous['build']}")
dest.mkdir(mode=0o755, parents=True, exist_ok=True)
shutil.copyfile(archive, dest / f".{name}.tmp")
os.chmod(dest / f".{name}.tmp", 0o644)
os.replace(dest / f".{name}.tmp", dest / name)
(dest / f".{platform}.json.tmp").write_text(manifest, encoding="utf-8")
os.chmod(dest / f".{platform}.json.tmp", 0o644)
os.replace(dest / f".{platform}.json.tmp", current)
keep = {name, previous["file"] if previous else name}
for old in dest.glob(f"daylex-{platform}-*.zip"):
    if old.name not in keep:
        old.unlink()
print(f"PUBLISHED={platform} {release['version']}+{release['build']}")
PY
    rm -rf -- "$3"
    ;;
  backup)
    if [[ "${2:-}" == stream ]]; then
      [[ "${3:-}" =~ ^daylex-[0-9]{8}T[0-9]{6}Z\.tar\.gz$ ]] || { echo "usage: daylex backup stream ARCHIVE" >&2; exit 2; }
      exec cat -- "${BACKUP_DIR}/${3}"
    fi
    shift
    exec /opt/daylex/bin/backup "${@:-latest}"
    ;;
  *) echo "usage: daylex on|off [--force]|status|key add NAME|key list|key revoke NAME|publish windows|macos DIR|backup [...]" >&2; exit 2 ;;
esac
