#!/usr/bin/env bash
# 07-12, second attempt: queue_jev.sh's smoke run showed the SDK's llama.cpp dialect drops TTS's n and sampling (one
# distinct candidate per region); jev_bench.py now samples as vLLM would. After the layout queue: the smoke pair again,
# stopping here unless the samples are real (raw candidates > 1); then hard1, extreme1 and the dense table (probe_d.py).
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src7/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
while systemctl is-active -q daylex-layout-queue; do sleep 30; done
echo "layout queue done $(date +%T)"

bench() {  # bench SET OUT [--only ...]
  local set=$1 out=$2
  shift 2
  $P/jev_run.sh $out/logs "$PY" $P/jev_bench.py read $out $set "$@" > $out.read.log 2>&1
  echo "$(basename $out) read: $(grep -c ' s \[' $out.read.log) files $(date +%T)"
  "$PY" $P/jev_bench.py score $out $set > $out.score.txt 2>&1
  "$PY" -m evals.fidelity score $set --into read-jev > $set/report-jev.txt 2>&1
}

J=$F/jev2
mkdir -p $J
bench $F/hard1 $J/smoke --only atto-10__fax204 fatture-10__stamp
cat $J/smoke.score.txt
mv $F/hard1/read-jev $J/smoke-read && mv $F/hard1/report-jev.txt $J/smoke-report.txt
if ! grep -q "^raw candidates per region: {[0-9: ,]*[2-9]:" $J/smoke.score.txt; then
  echo "no sampled candidates: stopped $(date +%T)"
  exit 1
fi
bench $F/hard1 $J/hard1
bench $F/extreme1 $J/extreme1
GPU=1 $P/with_minicpm.sh $P/probe-d-server.log "$PY" $P/probe_d.py $P/d $M/PP-DocLayoutV3_infer $M/paddle_upright table \
  > $P/d.out 2>&1
echo "queue done $(date +%T)"
