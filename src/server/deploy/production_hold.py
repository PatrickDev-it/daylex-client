"""Persistent user-requested production hold. No automatic release path."""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

HOLD = Path('/etc/daylex/production-hold.json')
UNITS = ('daylex-api', 'daylex-llm')
SYSTEMD = Path('/etc/systemd/system')
DROPIN = '90-daylex-production-hold.conf'


def held():
    return HOLD.exists()


def install():
    if os.geteuid() != 0:
        raise RuntimeError('Root required on the dedicated server')
    if not held():
        with HOLD.open('x') as stream:
            json.dump({'time': time.time(), 'reason': 'User requires production off until validated Italian legal agent specialization',
                       'automatic_release': False}, stream)
    dropin = '[Unit]\nConditionPathExists=!' + str(HOLD) + '\n'
    for name in UNITS:
        directory = SYSTEMD / (name + '.service.d')
        directory.mkdir(exist_ok=True)
        target = directory / DROPIN
        if target.exists() and target.read_text() != dropin:
            raise RuntimeError('Foreign production hold drop-in; refusing overwrite')
        if not target.exists():
            target.write_text(dropin)
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    for name in UNITS:
        subprocess.run(['systemctl', 'stop', name], check=True)
    for name in UNITS:
        state = subprocess.check_output(['systemctl', 'show', name, '-p', 'ActiveState', '--value'], text=True).strip()
        if state != 'inactive':
            raise RuntimeError('Production did not stop: ' + name + ' ' + state)
    print('PRODUCTION_HELD_OFF', flush=True)


if __name__ == '__main__':
    install()
