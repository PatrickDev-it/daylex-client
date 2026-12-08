#!/usr/bin/env bash
# 07-12: MiniCPM-OCR-Jev beside MiniCPM-OCR 1.0, as the authors deploy it on llama.cpp (docs/llamacpp_deploy_jev_en.md:
# the F16 GGUF and its mmproj, -ngl 99 -c 32768; the render+score service with sdk/backends/llamacpp.yaml), then a
# command with JEV_URL set; MiniCPM runs through with_minicpm.sh (GPU=1 here), unless MINICPM=0. Everything stops
# when the command ends.
# usage: [MINICPM=0] jev_run.sh LOGDIR CMD...
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
J=$F/engines/jev
SRC=$F/engines/minicpm-ocr-src/scripts/minicpm-ocr-jev
BIN=/srv/daylex/experiments/vert-20261127/llama-new/src/build/bin
logs=$1
shift
mkdir -p "$logs"
env LD_LIBRARY_PATH=$BIN "$BIN/llama-server" -m $J/models/MiniCPM-OCR-Jev-F16.gguf \
  --mmproj $J/models/mmproj-model-f16.gguf -ngl 99 -c 32768 --host 127.0.0.1 --port 18497 > "$logs/jev-engine.log" 2>&1 &
engine=$!
service=
trap 'kill $service $engine 2>/dev/null; wait $service $engine 2>/dev/null' EXIT
for _ in $(seq 300); do
  curl -fsS -m 2 http://127.0.0.1:18497/health 2>/dev/null | grep -q ok && break
  kill -0 $engine 2>/dev/null || { echo "jev engine exited"; exit 1; }
  sleep 1
done
grep -m1 "decision model type" "$logs/jev-engine.log"
(
  . $J/env.sh
  cd $SRC
  export JEV_BACKEND_CONFIG=sdk/backends/llamacpp.yaml HOST=127.0.0.1 RM_WORK_ROOT=$J/tmp
  exec bash sdk/start_render_score.sh 18500 http://127.0.0.1:18497
) > "$logs/jev-service.log" 2>&1 &
service=$!
for _ in $(seq 300); do
  curl -fsS -m 2 http://127.0.0.1:18500/healthz > "$logs/jev-healthz.json" 2>/dev/null && break
  kill -0 $service 2>/dev/null || { echo "jev service exited"; tail -20 "$logs/jev-service.log"; exit 1; }
  sleep 1
done
cat "$logs/jev-healthz.json"; echo
if [[ "${MINICPM:-1}" == 1 ]]; then
  JEV_URL=http://127.0.0.1:18500 GPU=1 $F/probe/with_minicpm.sh "$logs/minicpm.log" "$@"
else
  JEV_URL=http://127.0.0.1:18500 "$@"
fi
