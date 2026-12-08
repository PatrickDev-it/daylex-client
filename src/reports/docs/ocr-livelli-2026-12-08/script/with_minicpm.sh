#!/usr/bin/env bash
# 07-12: runs a command with MiniCPM-OCR served as daylex-ocr-model serves it (deploy/ocr.env and the unit's flags),
# on http://127.0.0.1:$PORT, and stops the server after it. GPU=1 puts the model on the card; SLOTS and CTX change the
# server's parallel slots and whole context (2 and 16384 in production: 8192 a slot).
# usage: [GPU=1] [SLOTS=2] [CTX=16384] [PORT=18499] with_minicpm.sh LOG CMD...
set -uo pipefail
M=/srv/daylex/models
BIN=/srv/daylex/experiments/vert-20261127/llama-new/src/build/bin
PORT=${PORT:-18499}
log=$1
shift
layers=0 attn=off
[[ "${GPU:-0}" == 1 ]] && layers=99 attn=on
cuda=(CUDA_VISIBLE_DEVICES=)
[[ "${GPU:-0}" == 1 ]] && cuda=()
env -u OMP_THREAD_LIMIT LD_LIBRARY_PATH=$BIN "${cuda[@]}" "$BIN/llama-server" \
  --model $M/MiniCPM-OCR-1_0-Q8_0.gguf --mmproj $M/MiniCPM-OCR-1_0-mmproj-f16-4x.gguf --alias minicpm-ocr \
  --model-draft $M/dspark-MiniCPM-OCR-1_0-Q8_0.gguf --spec-type draft-dspark --spec-draft-n-max 15 \
  --host 127.0.0.1 --port $PORT --n-gpu-layers $layers --gpu-layers-draft $layers --flash-attn $attn \
  --threads 8 --ctx-size ${CTX:-16384} --parallel ${SLOTS:-2} --cache-ram 0 --jinja --reasoning off --no-webui \
  > "$log" 2>&1 &
server=$!
trap 'kill $server 2>/dev/null; wait $server 2>/dev/null' EXIT
for _ in $(seq 300); do
  curl -fsS -m 2 http://127.0.0.1:$PORT/health 2>/dev/null | grep -q ok && break
  kill -0 $server 2>/dev/null || { echo "llama-server exited"; exit 1; }
  sleep 1
done
OCR_URL=http://127.0.0.1:$PORT "$@"
