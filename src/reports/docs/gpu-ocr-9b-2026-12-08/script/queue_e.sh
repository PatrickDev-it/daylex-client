#!/usr/bin/env bash
# 08-12, after queue_d: the 9B's own levers, alone on the card, one variable at a time against llm-v1 (LoRA, ubatch
# 512, no prompt RAM cache): the adapter's cost, ubatch 1024, and the prompt RAM cache on conversations of three turns
# with 8 users over the 4 slots (a run's later steps resend what came before; with more users than slots a
# conversation loses its slot between turns).
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue5; do sleep 20; done
LORA= bash $S/phase.sh $P llm llm-base 300
UB=1024 bash $S/phase.sh $P llm llm-v1-ub1024 300
bash $S/phase.sh $P llm llm-v1-turns-cram0 480 --clients 8 --turns 3
CRAM=8192 bash $S/phase.sh $P llm llm-v1-turns-cram8g 480 --clients 8 --turns 3
echo "queue_e done $(date -u +%T)"
