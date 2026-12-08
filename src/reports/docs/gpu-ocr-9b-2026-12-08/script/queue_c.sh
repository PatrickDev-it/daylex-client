#!/usr/bin/env bash
# 08-12, after queue_b (best so far: 2 pages x 4 Paddle threads on the 8 freed CPUs, 19.1 files/min): the brackets
# around it, 3 pages x 3 threads and 2 pages x 6 threads.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue3; do sleep 20; done
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" PDX=3 WMEM=6G bash $S/phase.sh $P ocr ocr-p3-w3-c8-t3 3 3
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" PDX=6 bash $S/phase.sh $P ocr ocr-p2-w2-c8-t6 2 2
echo "queue_c done $(date -u +%T)"
