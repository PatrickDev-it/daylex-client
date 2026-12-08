#!/usr/bin/env bash
# 08-12: probe_e's single-table pages read whole on CPU, as daylex-ocr-model serves them (8 threads, 2 slots of 8192).
# rfc/068 said the 64 x 8 table does not finish in 180 s on CPU: that run (queue_e.sh, cpu8192) served the model with
# OMP_THREAD_LIMIT=1 inherited from the queue, one thread of 8. Waits for queue_gcpu.sh, so one CPU run at a time.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
while systemctl is-active -q daylex-probe-gcpu; do sleep 20; done
cd $F/src10/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
echo "start $(date +%T)"
rm -rf $P/e/cpu8192-8t
CTX=16384 SLOTS=2 SLOT=8192 $P/with_minicpm.sh $P/e/cpu8192-8t-server.log "$PY" $P/probe_e.py $P/e/cpu8192-8t \
  $M/PP-DocLayoutV3_infer $M/paddle_upright > $P/e/cpu8192-8t.out 2>&1
echo "queue done $(date +%T)"
