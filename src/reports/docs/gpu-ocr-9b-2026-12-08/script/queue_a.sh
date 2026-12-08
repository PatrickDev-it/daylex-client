#!/usr/bin/env bash
# 08-12, after ocr-p2-w2 (the worker's production limits: 200% of 4 CPUs): the worker given the 8 CPUs the OCR model
# server no longer needs on the GPU, then 4 pages at once, then 16 CPUs (the ceiling), then the 9B alone.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue; do sleep 20; done
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" bash $S/phase.sh $P ocr ocr-p2-w2-c8 2 2
QUOTA=800% CPUS="8 9 10 11 20 21 22 23" WMEM=6G bash $S/phase.sh $P ocr ocr-p4-w4-c8 4 4
QUOTA=1600% CPUS="4 5 6 7 8 9 10 11 16 17 18 19 20 21 22 23" WMEM=6G bash $S/phase.sh $P ocr ocr-p4-w4-c16 4 4
bash $S/phase.sh $P llm llm-v1 600
echo "queue_a done $(date -u +%T)"
