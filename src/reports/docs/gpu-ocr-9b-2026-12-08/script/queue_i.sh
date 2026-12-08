#!/usr/bin/env bash
# 08-12, after queue_h: the common case rather than the worst, one person asking the 9B while a case file comes in.
# The 9B alone with one client, then beside the worker reading hard1 with the layout on the card, two slots and one.
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
while systemctl is-active -q daylex-perf-queue9; do sleep 20; done
GL=(LDEV=gpu WVENV=ocrgpu)
bash $S/phase.sh $P llm llm-v1-c1 300 --clients 1
env "${GL[@]}" LOADARGS="--clients 1" bash $S/phase.sh $P both both-gl-p2-w2-c1 2 2
env "${GL[@]}" LOADARGS="--clients 1" bash $S/phase.sh $P both both-gl-p1-w2-c1 1 2
echo "queue_i done $(date -u +%T)"
