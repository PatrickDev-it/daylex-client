#!/usr/bin/env bash
# Daylex owns the GPU while it runs: the host is shared, and the model needs ~14.3 of 15.8 GB.
# Run by paperagent-priority.service, which paperagent-llm requires, as /opt/paperagent/bin/gpu-priority:
#   hold     pause the other GPU queues' workers, end every other GPU process, tell systemd the
#            GPU is free, then keep it free until stopped; SIGTERM resumes the paused workers
#   release  resume the paused workers (ExecStopPost: also after hold died)
#   status   GPU memory, the GPU processes that are not Daylex's, and the workers
# Keys in /etc/paperagent/priority.env, no defaults.
set -uo pipefail

: "${PRIORITY_PAUSE_REGEX?missing in priority.env}" "${PRIORITY_GRACE_S:?missing in priority.env}" \
  "${PRIORITY_POLL_S:?missing in priority.env}" "${PRIORITY_MAX_FOREIGN_MIB:?missing in priority.env}"

describe() { ps -o pid=,user=,etime=,args= -p "$1" 2>/dev/null | cut -c1-160; }

state() { sed -n 's/^State:[[:space:]]*\([A-Za-z]\).*/\1/p' "/proc/$1/status" 2>/dev/null; }

# Exited, or a zombie of a paused parent: either way it no longer holds GPU memory.
gone() { local s; s="$(state "$1")"; [[ -z "$s" || "$s" == Z ]]; }

gpu_used_mib() {
  local used
  used="$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 2>/dev/null | head -1)"
  [[ "$used" =~ ^[0-9]+$ ]] && echo "$used"
}

# Every process with a CUDA context: nvidia-smi's list, and /dev/nvidia-uvm's users for when NVML
# does not answer (driver/library mismatch).
gpu_pids() {
  { nvidia-smi --query-compute-apps=pid --format=csv,noheader 2>/dev/null
    fuser /dev/nvidia-uvm 2>/dev/null
  } | tr -cs '0-9' '\n' | grep -E '^[0-9]+$' | sort -un
}

# Not Daylex's (the paperagent-* units' cgroups), not the driver's daemon, and not a process that
# was given no GPU (CUDA_VISIBLE_DEVICES empty: a CPU job holds no GPU memory).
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

# Paused rather than ended: a worker would start its next job the moment the current one is
# evicted, and that would be evicted too, failing the whole queue instead of keeping it waiting.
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
    # In the background, so that SIGTERM is handled at once.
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
