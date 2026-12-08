#!/usr/bin/env bash
# 08-12: the CPU phase of queue_g.sh again. Its first run served the model with OMP_THREAD_LIMIT=1, inherited from this
# queue (where it is the layout client's production setting): llama-server is built with OpenMP and ran on one thread
# of its 8. with_minicpm.sh now starts the server without that limit; the client keeps it.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
OLD=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src10/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
echo "start $(date +%T)"
rm -rf $P/g-cpu
$P/with_minicpm.sh $P/g-cpu-server.log "$OLD" $P/probe_g.py $P/g-cpu $M/PP-DocLayoutV3_infer $M/paddle_upright cpu \
  $F/hard1 > $P/g-cpu.out 2>&1
echo "queue done $(date +%T)"
