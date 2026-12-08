#!/usr/bin/env bash
# 07-12: after the extreme set's greedy reading, MiniCPM-OCR with the authors' TTS and Jev (jev_bench.py) on a smoke
# pair, then hard1 and extreme1, each scored by evals.fidelity; then the table too dense for a slot (probe_d.py).
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src7/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
while systemctl is-active -q daylex-fidelity-extreme1; do sleep 20; done
echo "extreme1 greedy done $(date +%T)"

bench() {  # bench SET OUT [--only ...]
  local set=$1 out=$2
  shift 2
  $P/jev_run.sh $out/logs "$PY" $P/jev_bench.py read $out $set "$@" > $out.read.log 2>&1
  echo "$(basename $out) read: $(grep -c ' s \[' $out.read.log) files $(date +%T)"
  "$PY" $P/jev_bench.py score $out $set > $out.score.txt 2>&1
  "$PY" -m evals.fidelity score $set --into read-jev > $set/report-jev.txt 2>&1
}

mkdir -p $F/jev
bench $F/hard1 $F/jev/smoke --only atto-10__fax204 fatture-10__stamp
head -30 $F/jev/smoke.score.txt
mv $F/hard1/read-jev $F/jev/smoke-read && mv $F/hard1/report-jev.txt $F/jev/smoke-report.txt
bench $F/hard1 $F/jev/hard1
bench $F/extreme1 $F/jev/extreme1
GPU=1 $P/with_minicpm.sh $P/probe-d-server.log "$PY" $P/probe_d.py $P/d $M/PP-DocLayoutV3_infer $M/paddle_upright table \
  > $P/d.out 2>&1
echo "queue done $(date +%T)"
