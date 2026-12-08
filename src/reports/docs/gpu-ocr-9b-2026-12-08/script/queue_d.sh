#!/usr/bin/env bash
# 08-12, after queue_c: PP-DocLayoutV4 on the card (paddlepaddle-gpu 3.3.1 cu130 in place of paddlepaddle 3.3.1, every
# other pin the lock's), the worker left at its production CPU limits (200% of 4 CPUs), then 4 pages at once.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue4; do sleep 20; done
LDEV=gpu WVENV=ocrgpu bash $S/phase.sh $P ocr ocr-gl-p2-w2 2 2
LDEV=gpu WVENV=ocrgpu WMEM=6G bash $S/phase.sh $P ocr ocr-gl-p4-w4 4 4
echo "queue_d done $(date -u +%T)"
