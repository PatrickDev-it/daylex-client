#!/usr/bin/env bash
# 08-12, after queue_a: the 8 freed CPUs with each Paddle model's threads sized to them (PaddleX gives each 10 by
# default: 2 or 4 layout models at once oversubscribe any share of the 5900X), one variable at a time.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue2; do sleep 20; done
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" PDX=4 bash $S/phase.sh $P ocr ocr-p2-w2-c8-t4 2 2
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" PDX=2 WMEM=6G bash $S/phase.sh $P ocr ocr-p4-w4-c8-t2 4 4
echo "queue_b done $(date -u +%T)"
