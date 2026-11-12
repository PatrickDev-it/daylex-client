"""Acquire pinned public quantizations on the dedicated server, without inference."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import time
import urllib.request
from pathlib import Path

REPO = 'unsloth/Qwen3.8-27B-GGUF'
REVISION = '4ca720788d1e01f1bff70c033e0d0028fd02e502'
ROOT = Path('/mnt/daylex-model-audit/daylex-qseries-20261105')
SUFFIXES = ('UD-IQ4_XS', 'UD-Q4_K_M', 'UD-Q5_K_M', 'UD-Q6_K', 'UD-Q6_K_L')
RESERVE_BYTES = 20_000_000_000


def record(name, data, root=None):
    path = (root or ROOT) / (name + '.json')
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(path)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def validate_manifest(data):
    if data['repository'] != REPO or data['revision'] != REVISION:
        raise ValueError('Unexpected existing manifest')
    rows = data['models']
    if [row['suffix'] for row in rows] != list(SUFFIXES):
        raise ValueError('Unexpected model inventory or order')
    for row in rows:
        name = f"Qwen3.8-27B-{row['suffix']}.gguf"
        if (row['file'] != name or row['url'] != f'https://huggingface.co/{REPO}/resolve/{REVISION}/{name}'
                or not re.fullmatch('[0-9a-f]{64}', row['sha256'])
                or not isinstance(row['bytes'], int) or row['bytes'] < 1_000_000_000):
            raise ValueError('Invalid pinned model provenance')
    return data


def require_space(root, remaining=0):
    if shutil.disk_usage(root).free < remaining + RESERVE_BYTES:
        raise RuntimeError('Insufficient space including reserve')


def manifest():
    target = ROOT / 'download-manifest.json'
    if target.exists():
        data = json.loads(target.read_text())
        return validate_manifest(data)
    with urllib.request.urlopen(f'https://huggingface.co/api/models/{REPO}/revision/{REVISION}?blobs=true', timeout=60) as response:
        model = json.load(response)
    if model['sha'] != REVISION:
        raise ValueError('Revision mismatch')
    siblings = {s['rfilename']: s for s in model['siblings']}
    rows = []
    for suffix in SUFFIXES:
        name = f'Qwen3.8-27B-{suffix}.gguf'
        info = siblings[name]
        lfs = info['lfs']
        size = info.get('size', lfs['size'])
        sha = lfs.get('sha256', lfs.get('oid', ''))
        if len(sha) != 64 or size < 1_000_000_000:
            raise ValueError('Incomplete public provenance')
        rows.append({'suffix': suffix, 'file': name, 'bytes': size, 'sha256': sha,
                     'url': f'https://huggingface.co/{REPO}/resolve/{REVISION}/{name}'})
    data = {'repository': REPO, 'revision': REVISION, 'models': rows,
            'native_q7_available': any('Q7' in n for n in siblings), 'created': time.time()}
    validate_manifest(data)
    record('download-manifest', data)
    return data


def fetch(row):
    target = ROOT / row['file']
    if target.exists():
        if target.stat().st_size != row['bytes'] or digest(target) != row['sha256']:
            raise ValueError('Existing final artifact differs: ' + row['file'])
        return {'file': row['file'], 'sha256': row['sha256'], 'already_verified': True}
    temporary = target.with_suffix('.gguf.part')
    offset = temporary.stat().st_size if temporary.exists() else 0
    if offset > row['bytes']:
        raise ValueError('Oversized partial artifact')
    require_space(ROOT, row['bytes'] - offset)
    if offset < row['bytes']:
        request = urllib.request.Request(row['url'], headers={'Range': f'bytes={offset}-'} if offset else {})
        with urllib.request.urlopen(request, timeout=120) as response:
            if offset and (response.status != 206 or not response.headers.get('Content-Range', '').startswith(f'bytes {offset}-')):
                raise ValueError('Server refused a verified resume; partial file preserved')
            with temporary.open('ab' if offset else 'xb') as stream:
                last = time.monotonic()
                while block := response.read(8 * 1024 * 1024):
                    stream.write(block)
                    offset += len(block)
                    if offset > row['bytes']:
                        raise ValueError('Download exceeds expected size')
                    if time.monotonic() - last > 15:
                        require_space(ROOT, row['bytes'] - offset)
                        record('download-progress', {'phase': 'downloading', 'file': row['file'],
                                                    'bytes': offset, 'total': row['bytes'], 'time': time.time()})
                        last = time.monotonic()
    if temporary.stat().st_size != row['bytes'] or digest(temporary) != row['sha256']:
        raise ValueError('Downloaded checksum mismatch; artifact preserved for diagnosis')
    temporary.rename(target)
    return {'file': row['file'], 'sha256': row['sha256'], 'bytes': row['bytes']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    if os.geteuid() != 0 or not Path('/opt/paperagent/api').is_dir() or not ROOT.is_dir():
        raise RuntimeError('Dedicated server and prepared private destination required')
    with (ROOT / 'download.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        data = manifest()
        print(json.dumps(data), flush=True)
        if not args.fetch:
            return
        missing = sum(max(0, r['bytes'] - ((ROOT / (r['file'] + '.part')).stat().st_size
                      if (ROOT / (r['file'] + '.part')).exists() else 0))
                      for r in data['models'] if not (ROOT / r['file']).exists())
        require_space(ROOT, missing)
        completed = []
        try:
            for row in data['models']:
                completed.append(fetch(row))
                record('download-verified', {'models': completed, 'time': time.time()})
                print('VERIFIED', row['file'], flush=True)
            record('download-progress', {'phase': 'complete', 'models': len(completed), 'time': time.time()})
        except Exception as exc:
            record('download-error', {'type': type(exc).__name__, 'message': str(exc), 'time': time.time()})
            raise


if __name__ == '__main__':
    main()
