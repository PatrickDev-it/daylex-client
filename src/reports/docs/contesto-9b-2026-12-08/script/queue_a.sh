#!/usr/bin/env bash
# 08-12: the release's 9B (daylex-v1, KV q4_0) from 8k to 250k tokens, then one variable at a time: the KV cache at
# q8_0 and at f16 (the ceiling: it does not fit beside the OCR), the base model without the adapter, and the release's
# 9B reasoning before it answers (production asks without: the smoke run missed every two-hop question at 8k).
set -uo pipefail
P=/tmp/daylex-ctx-064
S=$P/script
L=(8000 32000 64000 128000 192000 250000)
bash $S/run.sh $P v1-q4 q4_0 v1 "${L[@]}"
bash $S/run.sh $P v1-q8 q8_0 v1 "${L[@]}"
bash $S/run.sh $P v1-f16 f16 v1 "${L[@]}"
bash $S/run.sh $P base-q4 q4_0 base "${L[@]}"
THINK=1 FILES=2 bash $S/run.sh $P v1-q4-think q4_0 v1 8000 64000 128000 250000  # ~1 min a question
echo "queue_a done $(date -u +%T)"
