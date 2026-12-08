#!/usr/bin/env bash
# 08-12: rfc/070 §1 and §4, rfc/068 §3. set4 (the everyday set) read by production's 1.0.5/V3 and by 1.0.6/V4 with the
# deformation correction, both from src10 (master ec7e3cf, page_ocr 0.4.0); then the 3-strip re-reading on hard1's
# real tables and on short dense tables (GPU), and its cost on the CPU (probe_g.py). One run at a time.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
E=$F/engines
M=/srv/daylex/models
OLD=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
NEW=$E/sdk106env/bin/python
V4=$E/layout-v4/PP-DocLayoutV4_infer
cd $F/src10/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
echo "start $(date +%T)"
bench() {  # bench SET INTO PYTHON OVERRIDES
  local set=$1 into=$2 py=$3 overrides=$4
  rm -rf $set/$into
  GPU=1 $P/with_minicpm.sh $set/server-$into.log "$py" $P/sdk_bench.py $set $into "$overrides" > $set/run-$into.log 2>&1
  "$OLD" -m evals.fidelity score $set --into $into > $set/report-$into.txt 2>&1
  echo "$(basename $set) $into $(date +%T)"
}
bench $F/set4 read-105v3 $OLD '{}'
bench $F/set4 read-106v4d $NEW "{\"layout\": {\"provider\": \"ppdoclayout4_paddlex\", \"model_dir\": \"$V4\", \"use_layout_deform\": true}}"
for mode in real short; do
  rm -rf $P/g-$mode
  GPU=1 $P/with_minicpm.sh $P/g-$mode-server.log "$OLD" $P/probe_g.py $P/g-$mode $M/PP-DocLayoutV3_infer \
    $M/paddle_upright $mode $F/hard1 > $P/g-$mode.out 2>&1
  echo "strips $mode $(date +%T)"
done
rm -rf $P/g-cpu
$P/with_minicpm.sh $P/g-cpu-server.log "$OLD" $P/probe_g.py $P/g-cpu $M/PP-DocLayoutV3_infer $M/paddle_upright cpu \
  $F/hard1 > $P/g-cpu.out 2>&1
echo "queue done $(date +%T)"
