#!/usr/bin/env bash
set -uo pipefail

: "${PRIORITY_PAUSE_REGEX?missing in priority.env}" "${PRIORITY_GRACE_S:?missing in priority.env}" \
  "${PRIORITY_POLL_S:?missing in priority.env}" "${PRIORITY_MAX_FOREIGN_MIB:?missing in priority.env}"

describe() { ps -o pid=,user=,etime=,args= -p "$1" 2>/dev/null | cut -c1-160; }

state() { sed -n 's/^State:[[:space:]]*\([A-Za-z]\).*/\1/p' "/proc/$1/status" 2>/dev/null; }

gone() { local s; s="$(state "$1")"; [[ -z "$s" || "$s" == Z ]]; }

gpu_used_mib() {
  local used
  used="$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1)"
  [[ "$used" =~ ^[0-9]+$ ]] && echo "$used"
}

gpu_pids() {
  { nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null
    fuser /dev/nvidia-uvm 2>/dev/null
  } | tr -cs '0-9' '\n' | grep -E '^[0-9]+$' | sort -un
}

foreign() {
  local pid
  for pid in $(gpu_pids); do
    [[ -r "/proc/${pid}/cgroup" ]] || continue
    grep -q 'paperagent-' "/proc/${pid}/cgroup" && continue
    [[ "$(cat "/proc/${pid}/comm" 2>/dev/null)" == nvidia-persistenced ]] && continue
    tr '\0' '\n' < "/proc/${pid}/environ" 2>/dev/null | grep -qx 'CUDA_VISIBLE_DEVICES=' && continue
    echo "$pid"
  done
}

workers() { [[ -n "$PRIORITY_PAUSE_REGEX" ]] && pgrep -f -- "$PRIORITY_PAUSE_REGEX"; }

pause() {
  local pid
  for pid in $(workers); do
    [[ "$(state "$pid")" == T ]] && continue
    echo "pause: $(describe "$pid")"
    kill -STOP "$pid" 2>/dev/null
  done
}

release() {
  local pid
  for pid in $(workers); do
    [[ "$(state "$pid")" == T ]] || continue
    echo "resume: $(describe "$pid")"
    kill -CONT "$pid" 2>/dev/null
  done
}

evict() {
  local pids pid
  pids="$(foreign)"
  [[ -n "$pids" ]] || return 0
  for pid in $pids; do
    echo "evict: $(describe "$pid")"
    kill -TERM "$pid" 2>/dev/null
  done
  for _ in $(seq 1 "$PRIORITY_GRACE_S"); do
    pids="$(for pid in $pids; do gone "$pid" || echo "$pid"; done)"
    [[ -n "$pids" ]] || return 0
    sleep 1
  done
  for pid in $pids; do
    echo "kill: ${pid} still running after ${PRIORITY_GRACE_S}s"
    kill -KILL "$pid" 2>/dev/null
  done
}

hold() {
  trap 'release; exit 0' TERM INT
  pause
  evict
  local used=""
  for _ in $(seq 1 30); do
    used="$(gpu_used_mib)"
    [[ -z "$used" || "$used" -le "$PRIORITY_MAX_FOREIGN_MIB" ]] && break
    sleep 1
  done
  if [[ -z "$used" ]]; then
    echo "warning: nvidia-smi does not answer, GPU memory not checked"
  elif [[ "$used" -gt "$PRIORITY_MAX_FOREIGN_MIB" ]]; then
    echo "GPU still holds ${used} MiB after every other process was ended" >&2
    release
    exit 1
  fi
  systemd-notify --ready
  echo "ready: the GPU is Daylex's"
  while :; do
    sleep "$PRIORITY_POLL_S" &
    wait $!
    pause
    evict
  done
}

status() {
  local pid
  echo "gpu memory used: $(gpu_used_mib || echo '?') MiB"
  for pid in $(foreign); do echo "other GPU process: $(describe "$pid")"; done
  for pid in $(workers); do
    if [[ "$(state "$pid")" == T ]]; then echo "paused worker: $(describe "$pid")"
    else echo "running worker: $(describe "$pid")"; fi
  done
}

case "${1:-}" in
  hold) hold ;;
  release) release ;;
  status) status ;;
  *) echo "usage: gpu-priority hold|release|status" >&2; exit 2 ;;
esac
