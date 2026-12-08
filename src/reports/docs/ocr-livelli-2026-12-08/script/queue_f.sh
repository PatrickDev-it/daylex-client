#!/usr/bin/env bash
# 08-12, rfc/068 §3: probe_e's dense tables read in 1-4 horizontal strips (probe_f.py), production's slot of 8192, on the
# GPU as the benches were read. After queue_e.sh, so its CPU timings run alone.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src9/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
while systemctl is-active -q daylex-probe-e; do sleep 30; done
echo "start $(date +%T)"
rm -rf $P/f
GPU=1 CTX=16384 SLOTS=2 $P/with_minicpm.sh $P/f-server.log "$PY" $P/probe_f.py $P/f $M/PP-DocLayoutV3_infer \
  $M/paddle_upright 1 2 3 4 > $P/f.out 2>&1
echo "queue done $(date +%T)"
