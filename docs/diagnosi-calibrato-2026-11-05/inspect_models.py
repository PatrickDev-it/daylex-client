"""Read GGUF headers and host capacity only; never load or execute a model."""
import argparse
import collections
import datetime
import hashlib
import json
import pathlib
import shutil
import struct
import subprocess

ROOT = pathlib.Path('/srv/paperagent/experiments/q8-20261104')
FORMATS = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}


def inspect(path):
    with path.open('rb') as stream:
        def unpack(fmt):
            return struct.unpack('<' + fmt, stream.read(struct.calcsize('<' + fmt)))[0]

        def string():
            return stream.read(unpack('Q')).decode('utf-8')

        def value(kind):
            if kind == 8:
                return string()
            if kind == 9:
                element, count = unpack('I'), unpack('Q')
                return [value(element) for _ in range(count)]
            return unpack(FORMATS[kind])

        assert stream.read(4) == b'GGUF'
        version, n, nkv = unpack('I'), unpack('Q'), unpack('Q')
        assert version == 3
        metadata = {}
        for _ in range(nkv):
            key = string()
            data = value(unpack('I'))
            if key.startswith('tokenizer.') or isinstance(data, list):
                metadata[key] = {'sha256_json': hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()}
            else:
                metadata[key] = data
        tensors = []
        for _ in range(n):
            name = string()
            shape = [unpack('Q') for _ in range(unpack('I'))]
            tensors.append({'name': name, 'shape': shape, 'type': unpack('I'), 'offset': unpack('Q')})
    return {'path': str(path), 'bytes': path.stat().st_size, 'metadata': metadata,
            'tensor_count': n, 'types': dict(collections.Counter(t['type'] for t in tensors)), 'tensors': tensors}


paths = {'baseline': pathlib.Path('/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf'),
         'candidate': ROOT / 'Qwen3.8-27B-Daylex-Mixed.gguf', 'q8': ROOT / 'Qwen3.8-27B-Q8_0.gguf'}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--directory', type=pathlib.Path)
args = parser.parse_args()
if args.directory:
    paths.update({p.stem: p for p in sorted(args.directory.glob('*.gguf'))})
models = {name: inspect(path) for name, path in paths.items()}
out = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'mode': 'headers_only_no_inference',
       'models': models, 'disk_free_bytes': shutil.disk_usage(ROOT).free,
       'disks': json.loads(subprocess.check_output(['lsblk', '-J', '-b', '-o', 'NAME,SIZE,FSTYPE,MOUNTPOINTS'], text=True)),
       'services': subprocess.run(['systemctl', 'is-active', 'paperagent-api', 'paperagent-llm',
                                  'paperagent-q8-pipeline', 'paperagent-q8-reference-recovery'],
                                 text=True, capture_output=True).stdout.splitlines()}
assert models['baseline']['tensor_count'] == models['q8']['tensor_count'] == models['candidate']['tensor_count']
print(json.dumps(out, ensure_ascii=False))
