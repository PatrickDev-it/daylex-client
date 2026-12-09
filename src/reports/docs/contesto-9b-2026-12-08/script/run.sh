#!/usr/bin/env bash
# rfc/064 §1: how long a case file the 9B still reads exactly. One configuration: the 9B on its own, one slot of
# 262144 tokens (Qwen3.5's native length), in a transient unit daylex-ctx-llm (uid trainer, nice 19), asked the
# questions of evals.long_context at each length. Everything under $P, this run's own /tmp folder.
#   run.sh P LABEL KV LORA LENGTHS...   KV: q4_0, q8_0 or f16; LORA: v1 or base
#   FILES: files per length (5); THINK=1: the model reasons before it answers (production does not)
# $P/evals holds evals/{__init__,stats,long_context}.py; results in $P/out/LABEL.{jsonl,log,vram}.
set -uo pipefail
P=$1 label=$2 kv=$3 lora=$4
shift 4
BIN=/srv/daylex/experiments/vert-20261127/llama-new/src/build/bin  # llama.cpp 15fcfc7, the release's one build
M=/srv/daylex/models
PORT=18940
CTX=262144
out=$P/out/$label
mkdir -p "$P/out" "$P/log"
rm -f "$out.jsonl"
exec > >(tee -a "$out.log") 2>&1
adapter=()
[[ $lora == v1 ]] && adapter=(--lora "$M/vertical/qwen3.5-9b-daylex-v1/adapter.gguf")
stop() {
  [[ -n ${sampler:-} ]] && kill "$sampler" 2>/dev/null
  sudo -n systemctl stop daylex-ctx-llm 2>/dev/null
  return 0
}
trap stop EXIT
used() { nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1; }
echo "== $label kv=$kv lora=$lora ctx=$CTX lengths=$* $(date -u +%FT%TZ)"
base=$(used)
sudo -n systemd-run --collect -q --unit=daylex-ctx-llm --uid=trainer --nice=19 -p MemoryMax=16G \
  -p "StandardOutput=append:$P/log/$label-llm.log" -p StandardError=inherit -E "LD_LIBRARY_PATH=$BIN" \
  "$BIN/llama-server" --model "$M/Qwen3.5-9B-Q4_K_M.gguf" "${adapter[@]}" --alias qwen3.5-9b \
  --host 127.0.0.1 --port $PORT --n-gpu-layers 999 --flash-attn on --ctx-size $CTX --parallel 1 \
  --cache-type-k "$kv" --cache-type-v "$kv" --batch-size 2048 --ubatch-size 512 --threads 4 --load-mode none \
  --cache-ram 0 --jinja --metrics --no-webui
for _ in $(seq 300); do curl -fsS -m 2 "http://127.0.0.1:$PORT/health" 2>/dev/null | grep -q '"ok"' && break; sleep 1; done
curl -fsS -m 2 "http://127.0.0.1:$PORT/health" | grep -q '"ok"' || { echo "not healthy"; tail -5 "$P/log/$label-llm.log"; exit 1; }
echo "9B loaded: $(($(used) - base)) MiB (card $(used))"
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 500 > "$out.vram" &
sampler=$!
(cd "$P" && PYTHONDONTWRITEBYTECODE=1 nice -n 19 python3 -m evals.long_context ask "http://127.0.0.1:$PORT" \
  "$out.jsonl" --lengths "$@" --files "${FILES:-5}" --label "$label" ${THINK:+--think})
echo "9B peak: $(($(sort -n "$out.vram" | tail -1) - base)) MiB (card $(sort -n "$out.vram" | tail -1))"
(cd "$P" && python3 -m evals.long_context summary "$out.jsonl")
echo "== done $label $(date -u +%FT%TZ)"
