#!/usr/bin/env bash
# 08-12, after queue_g: with the layout on the card the 9B lost 60% on its first token's p95 while the worker read
# hard1 (34% on decoding), with the layout on the CPU 24%; both over the 15% gate. The gentler side of the curve: one
# OCR slot, one page or two at once (the second page's layout overlapping the first's words).
set -uo pipefail
P=/tmp/daylex-perf-074
S=$P/script
GL=(LDEV=gpu WVENV=ocrgpu)
env "${GL[@]}" bash $S/phase.sh $P both both-gl-p1-w1 1 1
env "${GL[@]}" bash $S/phase.sh $P both both-gl-p1-w2 1 2
echo "queue_h done $(date -u +%T)"
