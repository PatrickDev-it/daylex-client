#!/usr/bin/env bash
# 07-12: SDK 1.0.6 and PP-DocLayoutV4 against production's 1.0.5 and V3, one variable at a time on hard1 and extreme1,
# MiniCPM-OCR on the GPU as the sets' own readings were made: 1.0.5/V3 again (the noise between two runs), 1.0.6/V3
# (the SDK alone), 1.0.6/V4 (the layout model), 1.0.6/V4 with the page deformation correction. After queue_jev.sh.
set -uo pipefail
F=/srv/daylex/experiments/vert-20261127/fidelity
P=$F/probe
E=$F/engines
OLD=/srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python
NEW=$E/sdk106env/bin/python
V3=/srv/daylex/models/PP-DocLayoutV3_infer
V4=$E/layout-v4/PP-DocLayoutV4_infer
cd $F/src7/server
export PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr OMP_THREAD_LIMIT=1
while systemctl is-active -q daylex-jev-queue; do sleep 30; done
echo "jev queue done $(date +%T)"
run() {  # run SET INTO PYTHON OVERRIDES
  local set=$1 into=$2 py=$3 overrides=$4
  GPU=1 $P/with_minicpm.sh $set/server-$into.log "$py" $P/sdk_bench.py $set $into "$overrides" > $set/run-$into.log 2>&1
  "$OLD" -m evals.fidelity score $set --into $into > $set/report-$into.txt 2>&1
  echo "$(basename $set) $into $(date +%T)"
}
for set in $F/hard1 $F/extreme1; do
  run $set read-105v3 $OLD '{}'
  run $set read-106v3 $NEW "{\"layout\": {\"provider\": \"ppdoclayout3_paddlex\", \"model_dir\": \"$V3\"}}"
  run $set read-106v4 $NEW "{\"layout\": {\"provider\": \"ppdoclayout4_paddlex\", \"model_dir\": \"$V4\"}}"
  run $set read-106v4d $NEW "{\"layout\": {\"provider\": \"ppdoclayout4_paddlex\", \"model_dir\": \"$V4\", \"use_layout_deform\": true}}"
done
echo "layout queue done $(date +%T)"
