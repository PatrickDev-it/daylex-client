#!/usr/bin/env bash
# 07-12: a court file of 10,000 pages (evals.fidelity long: the generator's documents with their text layer, hard1's
# and extreme1's scans among them, blank, sideways, A6, A0 and hybrid pages), read as production reads it: attached
# with the OCR deadline, then the background's batches; MiniCPM-OCR on the GPU as the sets' readings were made. After
# the long file is made and the Jev queue is done.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src8/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
while systemctl is-active -q daylex-long-make daylex-jev2-queue daylex-layout-queue; do sleep 30; done
echo "start $(date +%T)"
[[ -f $F/long/long.pdf ]] || { echo "no long.pdf"; exit 1; }
GPU=1 $P/with_minicpm.sh $F/long/server.log bash -c '"$0" -m evals.fidelity long read "$1" --ocr-url "$OCR_URL" \
  --layout-dir "$2" --upright-dir "$3"' "$PY" $F/long $M/PP-DocLayoutV3_infer $M/paddle_upright > $F/long/read.log 2>&1
echo "read $(date +%T)"
"$PY" -m evals.fidelity long score $F/long > $F/long/report.txt 2>&1
echo "queue done $(date +%T)"
