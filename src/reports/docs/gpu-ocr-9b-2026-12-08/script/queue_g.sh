#!/usr/bin/env bash
# 08-12, after queue_f: the layout on the card read hard1 at 53 files/min within the production worker's limits (200%
# of 4 CPUs), 2 or 4 pages alike. Whether the worker's CPU still bounds it (the 8 freed CPUs), then the contention
# with the GPU layout on hard1 and on set4 (the release's fidelity bench).
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue7; do sleep 20; done
GL=(LDEV=gpu WVENV=ocrgpu)
env "${GL[@]}" QUOTA=800% "CPUS=8 9 10 11 20 21 22 23" PDX=4 bash $S/phase.sh $P ocr ocr-gl-p2-w2-c8-t4 2 2
env "${GL[@]}" bash $S/phase.sh $P both both-gl-p2-w2 2 2
env "${GL[@]}" bash $S/phase.sh $P both both-gl-p2-w2-set4 2 2 set4
echo "queue_g done $(date -u +%T)"
