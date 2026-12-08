#!/usr/bin/env bash
# 07-12: dm1 (make_dm.py: extreme1 dot-matrix pages, as they are and with the dots joined) read as the sets were, GPU.
while systemctl is-active -q daylex-long-queue daylex-long-make daylex-jev2-queue daylex-layout-queue; do sleep 30; done
GPU=1 SRC=/srv/daylex/experiments/vert-20261127/fidelity/src7 /srv/daylex/experiments/vert-20261127/fidelity/fidelity_read.sh /srv/daylex/experiments/vert-20261127/fidelity/dm1 > /srv/daylex/experiments/vert-20261127/fidelity/dm1/read.log 2>&1
echo dm-done $(date +%T)
