# shellcheck shell=bash
# rfc/074: the 9B and MiniCPM-OCR served as the release would serve them, side by side on the one GPU, each in a
# transient unit daylex-perf-* (uid trainer, nice 19) with its production unit's limits, everything under $P, this
# run's own /tmp folder. Sourced by setup.sh and phase.sh.
#   llm_up [llama args]      the 9B daylex-v1: Q4_K_M + LoRA, 4 slots of 32768, KV q4_0 (UB, CRAM change ubatch and
#                            prompt RAM cache; LORA= serves the base alone)
#   ocr_up PAR [cpu]         MiniCPM-OCR with PAR slots of 8192, on the GPU unless `cpu`
#   worker_up PAR WORKERS    daylex-ocr itself, ocr_worker from the OCR venv over $SOCK, WORKERS pages at once
#   down                     every daylex-perf-* unit of this run, the VRAM sampler with them
set -uo pipefail
P=${P:?the run folder}
V=/srv/daylex/experiments/vert-20261127
BIN=$V/llama-new/src/build/bin  # llama.cpp 15fcfc7: the 9B's recipe build and OCR_LLAMA_COMMIT
M=/srv/daylex/models
LORA=${LORA-$M/vertical/qwen3.5-9b-daylex-v1/adapter.gguf}
LAYOUT=$V/fidelity/engines/layout-v4/PP-DocLayoutV4_infer  # the tar's SHA-256 is install.sh's 77ecec9d...7670618
SERVER=$P/tree/src/server
LLM_PORT=18930
OCR_PORT=18931
SOCK=$P/run/worker.sock

unit() {  # NAME [systemd-run options] -- COMMAND...
  local name=$1
  shift
  sudo -n systemd-run --collect -q --unit="daylex-perf-$name" --uid=trainer --nice=19 \
    -p "StandardOutput=append:$P/log/$name.log" -p StandardError=inherit "$@"
}

wait_for() {  # SECONDS CURL-ARGS...: until the answer says ok
  local limit=$1
  shift
  for _ in $(seq "$limit"); do
    curl -fsS -m 2 "$@" 2>/dev/null | grep -q '"ok"' && return 0
    sleep 1
  done
  echo "not healthy: $*" >&2
  return 1
}

used_mib() { nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits | head -1; }

sample_vram() {  # FILE: the card's memory every 250 ms until down
  nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits -lms 250 > "$1" &
  echo $! > "$P/run/sampler.pid"
}

peak() { sort -n "$1" | tail -1; }

llm_up() {
  local lora=()
  [[ -n $LORA ]] && lora=(--lora "$LORA")
  unit llm -p MemoryMax=16G -E "LD_LIBRARY_PATH=$BIN" \
    "$BIN/llama-server" --model "$M/Qwen3.5-9B-Q4_K_M.gguf" "${lora[@]}" --alias qwen3.5-9b \
    --host 127.0.0.1 --port $LLM_PORT --n-gpu-layers 999 --flash-attn on \
    --ctx-size $((4 * 32768)) --parallel 4 --no-kv-unified --cache-type-k q4_0 --cache-type-v q4_0 \
    --batch-size 2048 --ubatch-size "${UB:-512}" --threads 4 --load-mode none --cache-ram "${CRAM:-0}" \
    --jinja --metrics --no-webui "$@"
  wait_for 300 "http://127.0.0.1:$LLM_PORT/health"
}

ocr_up() {
  local par=$1 layers=99 attn=on cuda=()
  [[ ${2:-} == cpu ]] && layers=0 attn=off cuda=(-E CUDA_VISIBLE_DEVICES=)
  unit ocrm -p MemoryMax=6G -p "CPUAffinity=8 9 10 11 20 21 22 23" -E "LD_LIBRARY_PATH=$BIN" "${cuda[@]}" \
    "$BIN/llama-server" --model "$M/MiniCPM-OCR-1_0-Q8_0.gguf" --mmproj "$M/MiniCPM-OCR-1_0-mmproj-f16-4x.gguf" \
    --alias minicpm-ocr --model-draft "$M/dspark-MiniCPM-OCR-1_0-Q8_0.gguf" --spec-type draft-dspark \
    --spec-draft-n-max 15 --host 127.0.0.1 --port $OCR_PORT --n-gpu-layers $layers --gpu-layers-draft $layers \
    --flash-attn $attn --threads 8 --ctx-size $((8192 * par)) --parallel "$par" --cache-ram 0 \
    --jinja --reasoning off --no-webui
  wait_for 180 "http://127.0.0.1:$OCR_PORT/health"
}

worker_up() {  # the unit's limits (deploy/daylex-ocr.service) unless QUOTA and CPUS say otherwise; PDX: the threads of
  local par=$1 workers=$2 threads=()  # each Paddle model (PaddleX's PADDLE_PDX_CPU_NUM_THREADS, 10 when unset)
  [[ -n ${PDX:-} ]] && threads=(-E "PADDLE_PDX_CPU_NUM_THREADS=$PDX")
  # LDEV=gpu: the layout model on the card, from WVENV (an OCR venv with paddlepaddle-gpu instead of paddlepaddle)
  rm -f "$SOCK"
  unit ocrw -p "WorkingDirectory=$SERVER" -p "CPUQuota=${QUOTA:-200%}" -p "CPUAffinity=${CPUS:-8 9 20 21}" \
    -p MemoryMax="${WMEM:-3G}" \
    -E "OCR_MODEL_PORT=$OCR_PORT" -E OCR_MODEL_ALIAS=minicpm-ocr -E "OCR_LAYOUT_DIR=$LAYOUT" \
    -E "OCR_UPRIGHT_DIR=$M/paddle_upright" -E OCR_LAYOUT_PROVIDER=ppdoclayout4_paddlex -E OCR_LAYOUT_DEFORM=1 \
    -E "OCR_LAYOUT_DEVICE=${LDEV:-cpu}" -E "OCR_MODEL_PARALLEL=$par" -E "OCR_MODEL_CTX_SIZE=$((8192 * par))" \
    -E "RUNTIME_DIRECTORY=$P/run" -E "HOME=$P/home" -E "TMPDIR=$P/tmp" -E PYTHONDONTWRITEBYTECODE=1 "${threads[@]}" \
    "$P/${WVENV:-ocrvenv}/bin/python" -c '
import sys
from daylex_server.casefile import ocr
ocr.WORKERS = int(sys.argv[1])  # before ocr_worker imports it: the pages read at once
import uvicorn
uvicorn.run("daylex_server.ocr_worker:app", uds=sys.argv[2], access_log=False, timeout_graceful_shutdown=10)
' "$workers" "$SOCK"
  wait_for 240 --unix-socket "$SOCK" http://ocr/health
}

down() {
  [[ -s $P/run/sampler.pid ]] && kill "$(cat "$P/run/sampler.pid")" 2>/dev/null
  rm -f "$P/run/sampler.pid"
  for name in ocrw ocrm llm read load; do sudo -n systemctl stop "daylex-perf-$name" 2>/dev/null; done
  return 0
}
