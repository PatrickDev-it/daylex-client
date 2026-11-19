"""Read GGUF headers and public artifact identities without loading weights or secrets."""
import argparse
import hashlib
import json
import struct
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path('/srv/paperagent/experiments/q8-20261104')
BASELINE = Path('/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf')
SIZES = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def header(path):
    with path.open('rb') as stream:
        def read(size):
            data = stream.read(size)
            if len(data) != size:
                raise ValueError('Incomplete GGUF header')
            return data

        def number(fmt):
            return struct.unpack('<' + fmt, read(struct.calcsize('<' + fmt)))[0]

        def string():
            return read(number('Q')).decode('utf-8')

        def skip(kind):
            if kind == 8:
                read(number('Q'))
            elif kind == 9:
                subtype, count = number('I'), number('Q')
                if subtype in SIZES:
                    read(count * SIZES[subtype])
                else:
                    for _ in range(count):
                        skip(subtype)
            else:
                read(SIZES[kind])

        if read(4) != b'GGUF' or number('I') != 3:
            raise ValueError('Expected GGUF v3')
        tensors, count = number('Q'), number('Q')
        fields, values = {}, {}
        for _ in range(count):
            name, kind = string(), number('I')
            start = stream.tell()
            skip(kind)
            end = stream.tell()
            stream.seek(start)
            data = read(end - start)
            if name.startswith('imatrix.') and kind in (4, 5, 10, 11):
                values[name] = struct.unpack('<' + {4: 'I', 5: 'i', 10: 'Q', 11: 'q'}[kind], data)[0]
            if name.startswith(('tokenizer.', 'qwen35.', 'general.base_model.', 'general.architecture')):
                fields[name] = hashlib.sha256(data).hexdigest()
        infos = []
        for _ in range(tensors):
            name = string()
            shape = [number('Q') for _ in range(number('I'))]
            kind, offset = number('I'), number('Q')
            infos.append({'name': name, 'shape': shape, 'type': kind, 'offset': offset})
    return {'metadata_hashes': fields, 'metadata_values': values,
            'tensor_count': tensors, 'types': dict(Counter(i['type'] for i in infos)),
            'tensors': infos}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--imatrix', action='store_true')
    args = parser.parse_args()
    if args.imatrix:
        result = header(ROOT / 'imatrix.gguf')
        print(json.dumps({k: v for k, v in result.items() if k != 'tensors'}))
        return
    source = json.loads((ROOT / 'source.json').read_text())
    url = 'https://huggingface.co/api/models/' + source['repo'] + '/revision/' + source['revision'] + '?blobs=true'
    with urllib.request.urlopen(url, timeout=60) as response:
        remote = json.load(response)
    existing = next(s for s in remote['siblings'] if s['rfilename'] == BASELINE.name)
    with BASELINE.open('rb') as stream:
        baseline_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    a, b = header(BASELINE), header(ROOT / source['file']['rfilename'])
    differences = sorted(k for k in set(a['metadata_hashes']) | set(b['metadata_hashes'])
                         if a['metadata_hashes'].get(k) != b['metadata_hashes'].get(k))
    result = {'revision': source['revision'], 'baseline_sha256': baseline_sha,
              'baseline_matches_same_public_revision': existing['lfs']['sha256'] == baseline_sha,
              'architecture_tokenizer_metadata_differences': differences,
              'baseline': a, 'q8': b}
    (ROOT / 'artifact-identity.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k not in ('baseline', 'q8')}))


if __name__ == '__main__':
    main()
