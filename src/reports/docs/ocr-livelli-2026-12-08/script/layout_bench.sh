#!/usr/bin/env bash
# 07-12: layout_bench.py for V3 (prodenv, SDK 1.0.5) and V4 (sdk106env, SDK 1.0.6) at 1, 4 and 8 threads, 20 hard1 pages.
F=/srv/daylex/experiments/vert-20261127/fidelity
for t in 1 4 8; do
  echo "threads $t"
  OMP_NUM_THREADS=$t /srv/daylex/experiments/vert-20261127/ocr/prodenv/bin/python /srv/daylex/experiments/vert-20261127/fidelity/probe/layout_bench.py ppdoclayout3_paddlex /srv/daylex/models/PP-DocLayoutV3_infer $F/hard1 20 2>&1 | grep "^sdk"
  OMP_NUM_THREADS=$t /srv/daylex/experiments/vert-20261127/fidelity/engines/sdk106env/bin/python /srv/daylex/experiments/vert-20261127/fidelity/probe/layout_bench.py ppdoclayout4_paddlex /srv/daylex/experiments/vert-20261127/fidelity/engines/layout-v4/PP-DocLayoutV4_infer $F/hard1 20 2>&1 | grep "^sdk"
done
