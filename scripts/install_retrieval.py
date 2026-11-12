"""Install only the optional local CPU runtime; verify pinned public model bytes before publication."""
import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path('/opt/paperagent/retrieval'))
    args = parser.parse_args()
    deploy = Path(__file__).resolve().parents[1] / 'deploy'
    manifest = json.loads((deploy / 'retrieval-models.json').read_text())
    root = args.root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    venv = root / 'venv'
    if not venv.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(venv)], check=True)
    python = venv / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(deploy / 'retrieval-requirements.txt')], check=True)
    for name, model in manifest.items():
        folder = root / name
        folder.mkdir(exist_ok=True)
        for filename, record in model['files'].items():
            target = folder / filename
            if target.exists():
                with target.open('rb') as stream:
                    if hashlib.file_digest(stream, 'sha256').hexdigest() == record['sha256']:
                        continue
                raise ValueError('existing model differs from pinned artifact: ' + str(target))
            url = f'https://huggingface.co/{model["repository"]}/resolve/{model["revision"]}/{record["remote"]}'
            temp = target.with_suffix('.part')
            with urllib.request.urlopen(url, timeout=120) as response, temp.open('wb') as output:
                total, digest = 0, hashlib.sha256()
                while block := response.read(1024 * 1024):
                    total += len(block)
                    if total > record['bytes']:
                        raise ValueError('model exceeds pinned size')
                    digest.update(block)
                    output.write(block)
            if total != record['bytes'] or digest.hexdigest() != record['sha256']:
                raise ValueError('model artifact verification failed')
            temp.replace(target)
    (root / 'models.json').write_text(json.dumps(manifest, indent=2))
    print('Verified local retrieval runtime and pinned model artifacts.')


if __name__ == '__main__':
    main()
