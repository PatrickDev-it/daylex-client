#!/usr/bin/env bash
# 07-12: evals.fidelity read with another engine than production's, on the same pages and the same path.
# usage: SRC=dir engine_read.sh ENGINE SET_DIR [--only NAME...]
#   paddle-vl: PaddleOCR-VL 1.6 (official GGUF, revision in engines/paddleocr-vl-1.6) on llama-server, on the GPU;
#              its own layout pipeline (paddleocr 3.7.0 in vlenv) on the CPU.
#   teleocr:   TeleOCR (weights in engines/teleocr-weights, revision.txt) through engines/teleocr_page.py, in its own
#              venv (teleenv: torch 2.8, vLLM 0.11), on the GPU; teleocr-seg the same with its Segmentation layout.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
E=$F/engines
M=/srv/daylex/models
BIN=/srv/daylex/experiments/vert-20261127/llama-new/src/build/bin
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
SRC=${SRC:-$F/src6}
engine=$1
set_dir=$2
shift 2
case $engine in
  paddle-vl)
    PORT=18497
    P=$E/paddleocr-vl-1.6
    env LD_LIBRARY_PATH=$BIN "$BIN/llama-server" \
      --model $P/PaddleOCR-VL-1.6-GGUF.gguf --mmproj $P/PaddleOCR-VL-1.6-GGUF-mmproj.gguf --alias paddleocr-vl \
      --host 127.0.0.1 --port $PORT --n-gpu-layers 99 --flash-attn on --temp 0 \
      --ctx-size 32768 --parallel 4 --cache-ram 0 --jinja --no-webui \
      > "$set_dir/server-$engine.log" 2>&1 &
    server=$!
    trap 'kill $server 2>/dev/null; wait $server 2>/dev/null' EXIT
    for _ in $(seq 300); do
      curl -fsS -m 2 http://127.0.0.1:$PORT/health 2>/dev/null | grep -q ok && break
      kill -0 $server 2>/dev/null || { echo "llama-server exited"; exit 1; }
      sleep 1
    done
    args=(--engine paddle-vl --ocr-url http://127.0.0.1:$PORT --ocr-alias paddleocr-vl)
    PY=$E/vlenv/bin/python  # prodenv and paddlex[ocr]==3.7.2, pinned to prodenv's freeze (vlenv.freeze.txt)
    ;;
  teleocr|teleocr-seg)
    PORT=18496
    layout=Detection
    [[ $engine == teleocr-seg ]] && layout=Segmentation
    (cd $E && TELEOCR_MODEL=$E/teleocr-weights TELEOCR_LAYOUT=$layout TELEOCR_GPU=${TELEOCR_GPU:-0.35} TELEOCR_LEN=${TELEOCR_LEN:-16384} \
      VLLM_NO_USAGE_STATS=1 DO_NOT_TRACK=1 HF_HUB_OFFLINE=1 \
      exec $E/teleenv/bin/python -m uvicorn teleocr_page:app --host 127.0.0.1 --port $PORT) \
      > "$set_dir/server-$engine.log" 2>&1 &
    server=$!
    # vLLM's engine core is a child of its own and lets the card go after the service: wait for it, a minute at most
    trap 'kill $server 2>/dev/null; wait $server 2>/dev/null
          for _ in $(seq 60); do pgrep -u "$(id -u)" -f "VLLM::EngineCore" >/dev/null || break; sleep 1; done' EXIT
    for _ in $(seq 900); do
      curl -fsS -m 2 http://127.0.0.1:$PORT/health 2>/dev/null | grep -q ok && break
      kill -0 $server 2>/dev/null || { echo "teleocr service exited"; exit 1; }
      sleep 1
    done
    args=(--engine http --ocr-url http://127.0.0.1:$PORT)
    ;;
  *) echo "unknown engine $engine"; exit 2 ;;
esac
cd $SRC/server
PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1 "$PY" -m evals.fidelity read "$set_dir" \
  "${args[@]}" --layout-dir $M/PP-DocLayoutV3_infer --upright-dir $M/paddle_upright --into read-$engine "$@"
PYTHONPATH=.:../modules/doc_extract "$PY" -m evals.fidelity score "$set_dir" --into read-$engine \
  > "$set_dir/report-$engine.txt"
echo fidelity-done
