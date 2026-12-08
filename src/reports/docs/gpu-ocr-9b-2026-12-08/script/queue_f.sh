#!/usr/bin/env bash
# 08-12, queues c (second half), d and e again: they failed at their first line, the scripts carried CRLF line ends.
# Then the contention: the 9B under load while the worker reads hard1 at the best CPU configuration so far.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
C8=(QUOTA=800% "CPUS=8 9 10 11 20 21 22 23")
env "${C8[@]}" PDX=6 bash $S/phase.sh $P ocr ocr-p2-w2-c8-t6 2 2
LDEV=gpu WVENV=ocrgpu bash $S/phase.sh $P ocr ocr-gl-p2-w2 2 2
LDEV=gpu WVENV=ocrgpu WMEM=6G bash $S/phase.sh $P ocr ocr-gl-p4-w4 4 4
LORA= bash $S/phase.sh $P llm llm-base 300
UB=1024 bash $S/phase.sh $P llm llm-v1-ub1024 300
bash $S/phase.sh $P llm llm-v1-turns-cram0 480 --clients 8 --turns 3
CRAM=8192 bash $S/phase.sh $P llm llm-v1-turns-cram8g 480 --clients 8 --turns 3
env "${C8[@]}" PDX=4 bash $S/phase.sh $P both both-p2-w2-c8-t4 2 2
echo "queue_f done $(date -u +%T)"
