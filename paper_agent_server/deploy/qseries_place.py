"""Place verified public model files on the first NVMe; never touch production services."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from deploy import qseries_download as download

DESTINATION = Path('/srv/paperagent/experiments/qseries-20261105')
DEVICE = '/dev/nvme0n1p3'


def validate_destination(root):
    if root.resolve() != root or not root.is_dir():
        raise ValueError('Destination must be an existing real directory')
    device = subprocess.check_output(['findmnt', '-n', '-o', 'SOURCE', '--target', str(root)], text=True).strip()
    if device != DEVICE:
        raise RuntimeError('Destination is not the first NVMe: ' + device)
    return device


def remaining_bytes(rows, root):
    return sum(row['bytes'] for row in rows if not (root / row['file']).exists())


def preflight(rows):
    device = validate_destination(DESTINATION)
    free = shutil.disk_usage(DESTINATION).free
    required = remaining_bytes(rows, DESTINATION) + download.RESERVE_BYTES
    progress = json.loads((download.ROOT / 'download-progress.json').read_text())
    return {'time': time.time(), 'destination': str(DESTINATION), 'device': device,
            'free_bytes': free, 'required_bytes': required, 'space_ready': free >= required,
            'download_complete': progress.get('phase') == 'complete' and progress.get('models') == len(rows),
            'source': str(download.ROOT), 'model_count': len(rows), 'model_bytes': sum(r['bytes'] for r in rows)}


def copy_verified(row, source, destination):
    original = source / row['file']
    target = destination / row['file']
    partial = target.with_suffix('.gguf.copying')
    if any(p.is_symlink() for p in (original, target, partial)):
        raise ValueError('Model symlinks are not allowed during placement')
    if target.exists():
        if target.stat().st_size != row['bytes'] or download.digest(target) != row['sha256']:
            raise ValueError('Existing destination differs; refusing overwrite')
        return
    if not original.is_file() or original.stat().st_size != row['bytes']:
        raise ValueError('Source is missing or incomplete: ' + row['file'])
    download.require_space(destination, row['bytes'])
    # Only our unpublished partial is restarted. Originals and completed files are immutable.
    checksum = hashlib.sha256()
    copied = 0
    with original.open('rb') as reader, partial.open('wb') as writer:
        while block := reader.read(8 * 1024 * 1024):
            download.require_space(destination, row['bytes'] - copied)
            writer.write(block)
            checksum.update(block)
            copied += len(block)
        writer.flush()
        os.fsync(writer.fileno())
    if copied != row['bytes'] or checksum.hexdigest() != row['sha256']:
        raise ValueError('Source checksum mismatch; unpublished copy preserved')
    if download.digest(partial) != row['sha256']:
        raise ValueError('Destination checksum mismatch; unpublished copy preserved')
    # An atomic no-clobber publication; a concurrent final file is never replaced.
    os.link(partial, target)
    partial.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--copy', action='store_true')
    parser.add_argument('--wait-seconds', type=int, default=0)
    args = parser.parse_args()
    if os.geteuid() != 0 or not Path('/opt/paperagent/api').is_dir():
        raise RuntimeError('Dedicated server and root required')
    DESTINATION.mkdir(mode=0o700, parents=True, exist_ok=True)
    data = download.validate_manifest(json.loads((download.ROOT / 'download-manifest.json').read_text()))
    rows = data['models']
    deadline = time.monotonic() + max(0, args.wait_seconds)
    while True:
        status = preflight(rows)
        download.record('placement-preflight', status, DESTINATION)
        print(json.dumps(status), flush=True)
        if not args.copy or (status['space_ready'] and status['download_complete']):
            break
        if (download.ROOT / 'download-error.json').exists():
            raise RuntimeError('Download has a recorded error; inspect before copying')
        if time.monotonic() >= deadline:
            raise RuntimeError('Placement prerequisites not ready before deadline')
        time.sleep(min(15, max(0, deadline - time.monotonic())))
    if not args.copy:
        return
    with (download.ROOT / 'download.lock').open('a') as source_lock, (DESTINATION / 'placement.lock').open('a') as lock:
        fcntl.flock(source_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        progress = json.loads((download.ROOT / 'download-progress.json').read_text())
        if progress.get('phase') != 'complete' or progress.get('models') != len(rows):
            raise RuntimeError('Download is not complete; refusing placement')
        download.require_space(DESTINATION, remaining_bytes(rows, DESTINATION))
        completed = []
        for row in rows:
            copy_verified(row, download.ROOT, DESTINATION)
            completed.append({**row, 'path': str(DESTINATION / row['file'])})
            download.record('placement-progress', {'phase': 'copying', 'models': completed, 'time': time.time()}, DESTINATION)
            print('PLACED_AND_VERIFIED', row['file'], flush=True)
        download.record('download-manifest', data, DESTINATION)
        download.record('placement-progress', {'phase': 'complete', 'models': completed, 'time': time.time(),
                                              'source_preserved': True, 'production_unchanged': True}, DESTINATION)


if __name__ == '__main__':
    main()
