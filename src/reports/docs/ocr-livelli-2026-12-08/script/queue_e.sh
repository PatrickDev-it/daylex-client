#!/usr/bin/env bash
# 08-12, rfc/068: one-page dense tables (probe_e.py) read through production's adapter with page_ocr 0.4.0 (src9),
# with the server's slot at production's 8192 and at 12288 (the SDK's table budget of 8192 plus a whole-page prompt),
# on the GPU as the benches were read and on the CPU as production reads. One server at a time.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
M=/srv/daylex/models
PY=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
cd $F/src9/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
mkdir -p $P/e
run() {  # run NAME GPU CTX SLOT
  echo "$1 start $(date +%T)"
  rm -rf $P/e/$1
  GPU=$2 CTX=$3 SLOTS=2 SLOT=$4 $P/with_minicpm.sh $P/e/$1-server.log "$PY" $P/probe_e.py $P/e/$1 \
    $M/PP-DocLayoutV3_infer $M/paddle_upright > $P/e/$1.out 2>&1
  echo "$1 done $(date +%T)"
}
run gpu8192 1 16384 8192
run gpu12288 1 24576 12288
run cpu8192 0 16384 8192
run cpu12288 0 24576 12288
echo "queue done $(date +%T)"
