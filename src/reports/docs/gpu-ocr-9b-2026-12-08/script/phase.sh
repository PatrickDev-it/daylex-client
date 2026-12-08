#!/usr/bin/env bash
# rfc/074, one measurement at a time, everything stopped after it (trap). Results under $P/out/LABEL.
#   phase.sh P llm LABEL [SECONDS] [load.py args]   the 9B alone: loaded VRAM, then the load, then a long-prompt peak
#   phase.sh P ocr LABEL PAR WORKERS [cpu]          MiniCPM-OCR + daylex-ocr alone, hard1 read through the worker
#   phase.sh P both LABEL PAR WORKERS [SET]         both, the 9B under load while the worker reads SET (hard1)
# Environment: UB, CRAM, LORA (the 9B, see perf.sh), QUOTA, CPUS, WMEM (the worker), FILES (files at once,
# default 2 x WORKERS so the worker's queue never runs dry), LOADARGS (the 9B's load in `both`, load.py's options).
set -uo pipefail
export P=$1
here=$(cd "$(dirname "$0")" && pwd)
. "$here/perf.sh"
kind=$2 label=$3
shift 3
out=$P/out/$label
rm -rf "$out"
mkdir -p "$out"
trap down EXIT
exec > >(tee -a "$out/phase.log") 2>&1
echo "== $kind $label $* $(date -u +%FT%TZ) UB=${UB:-512} CRAM=${CRAM:-0} LORA=${LORA-v1} QUOTA=${QUOTA:-200%} CPUS=${CPUS:-8 9 20 21} PDX=${PDX:-10} LDEV=${LDEV:-cpu} WVENV=${WVENV:-ocrvenv}"
LOAD=(python3 "$here/load.py" "http://127.0.0.1:$LLM_PORT")
TRUTHS=(--truths "$P/sets/hard1/truth.json" "$P/sets/set4/truth.json")
api() { (cd "$SERVER" && nice -n 19 env PYTHONPATH=. TMPDIR="$P/tmp" XDG_CACHE_HOME="$P/cache" \
  PYTHONDONTWRITEBYTECODE=1 "$P/apivenv/bin/python" "$@"); }

read_set() {  # SET INTO WORKERS: the set through the running worker, timed, then scored and compared with 08-12's
  local set=$1 into=$2 workers=$3 started
  started=$(date +%s.%N)
  api -c '
import sys
from daylex_server.casefile import ocr
ocr.WORKERS = int(sys.argv[1])  # fascicolo sends this many pages at once, as the worker reads them
from evals import fidelity
sys.argv = ["fidelity", *sys.argv[2:]]
fidelity.main()
' "$workers" read "$P/sets/$set" --socket "$SOCK" --into "$into" --parallel "${FILES:-$((2 * workers))}" \
    > "$out/read-$set.log" 2>&1
  local took
  took=$(python3 -c "import time; print(round(time.time() - $started, 1))")
  local files
  files=$(ls "$P/sets/$set/$into" | wc -l)
  echo "read $set: $files files in $took s, $(python3 -c "print(round($files * 60 / $took, 2))") files/min"
  echo "$took" > "$out/read-$set.seconds"
  api -m evals.fidelity score "$P/sets/$set" --into "$into" > "$out/score-$set.txt" 2>&1
  api -m evals.fidelity compare "$P/sets/$set" ref-106v4d "$into" > "$out/compare-$set.txt" 2>&1
  python3 -c '
import collections, json, pathlib, statistics, sys
files = [json.loads(f.read_text()) for f in sorted(pathlib.Path(sys.argv[1]).glob("*.json"))]
seconds = sorted(f["seconds"] for f in files)
print("statuses", dict(collections.Counter(q.get("status") for f in files for q in f["quality"])),
      "| seconds a file: p50", seconds[len(seconds) // 2], "p95", seconds[int(0.95 * (len(seconds) - 1))],
      "max", seconds[-1])' "$P/sets/$set/$into"
}

case $kind in
  llm)
    seconds=${1:-600}
    shift || true
    base=$(used_mib)
    llm_up || exit 1
    echo "9B loaded: $(($(used_mib) - base)) MiB (card $(used_mib))"
    sample_vram "$out/vram.txt"
    "${LOAD[@]}" "$out/load.jsonl" "${TRUTHS[@]}" --seconds "$seconds" "$@" | tee "$out/load.json"
    "${LOAD[@]}" "$out/long.jsonl" "${TRUTHS[@]}" --seconds 60 --prompt-tokens 30000 --clients 4 | tee "$out/long.json"
    echo "9B peak: $(($(peak "$out/vram.txt") - base)) MiB (card $(peak "$out/vram.txt"))"
    ;;
  ocr)
    par=$1 workers=$2 where=${3:-gpu}
    base=$(used_mib)
    sample_vram "$out/vram.txt"
    ocr_up "$par" "$where" || exit 1
    echo "OCR model loaded: $(($(used_mib) - base)) MiB"
    worker_up "$par" "$workers" || exit 1
    echo "worker up: card $(used_mib) MiB"
    read_set hard1 "perf-$label" "$workers"
    echo "OCR peak: $(($(peak "$out/vram.txt") - base)) MiB (card $(peak "$out/vram.txt"))"
    ;;
  both)
    par=$1 workers=$2 set=${3:-hard1}
    base=$(used_mib)
    sample_vram "$out/vram.txt"
    llm_up || exit 1
    echo "9B loaded: card $(used_mib) MiB"
    ocr_up "$par" || exit 1
    worker_up "$par" "$workers" || exit 1
    echo "both loaded: $(($(used_mib) - base)) MiB (card $(used_mib))"
    # shellcheck disable=SC2086 # LOADARGS: load.py's options, word by word (--clients 1)
    "${LOAD[@]}" "$out/load.jsonl" "${TRUTHS[@]}" --seconds 7200 ${LOADARGS:-} > "$out/load.out" 2>&1 &
    loader=$!
    sleep 30  # the load at its pace before the pages arrive
    read_set "$set" "perf-$label" "$workers"
    took=$(cat "$out/read-$set.seconds")
    kill "$loader" 2>/dev/null
    wait "$loader" 2>/dev/null
    python3 "$here/load.py" x "$out/load.jsonl" --summary-only --until "$(python3 -c "print($took + 30)")" |
      tee "$out/load.json"
    echo "both peak: $(($(peak "$out/vram.txt") - base)) MiB (card $(peak "$out/vram.txt"), of $(nvidia-smi \
      --query-gpu=memory.total --format=csv,noheader,nounits) MiB)"
    ;;
  *)
    echo "unknown phase $kind" >&2
    exit 2
    ;;
esac
journalctl -q --no-pager -u 'daylex-perf-*' --since "-3h" -p warning 2>/dev/null | tail -5
echo "== done $label $(date -u +%FT%TZ)"
