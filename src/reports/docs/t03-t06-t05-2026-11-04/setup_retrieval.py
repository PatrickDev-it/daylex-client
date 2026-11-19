"""Install the isolated CPU runtime and immutable official model artifacts on gpu."""
import hashlib
import json
from pathlib import Path
import subprocess
import urllib.request

root = Path('/opt/paperagent/retrieval')
root.mkdir(exist_ok=True)
venv = root / 'venv'
if not venv.exists():
    subprocess.run(['python3', '-m', 'venv', str(venv)], check=True)
subprocess.run([str(venv / 'bin/pip'), 'install', 'onnxruntime==1.31.1', 'numpy==2.5.4',
                'tokenizers==0.23.3'], check=True)
specs = {
    'embedding': ('intfloat/multilingual-e5-small', '614241f622f53c4eeff9890bdc4f31cfecc418b3',
                  'onnx/model.onnx', 'mit'),
    'reranker': ('cross-encoder/mmarco-mMiniLMv2-L12-H384-v1', '1427fd652930e4ba29e8149678df786c240d8825',
                 'onnx/model_quint8_avx2.onnx', 'apache-2.0'),
}
manifest = {}
for key, (repo, revision, model, license_) in specs.items():
    folder = root / key
    folder.mkdir(exist_ok=True)
    files = {}
    for remote, local in [(model, 'model.onnx'), ('tokenizer.json', 'tokenizer.json'),
                          ('config.json', 'config.json'), ('README.md', 'modelcard.txt')]:
        path = folder / local
        if not path.exists():
            url = f'https://huggingface.co/{repo}/resolve/{revision}/{remote}'
            tmp = path.with_suffix('.part')
            with urllib.request.urlopen(url, timeout=120) as response, tmp.open('wb') as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            tmp.replace(path)
        files[local] = {'sha256': hashlib.file_digest(path.open('rb'), 'sha256').hexdigest(),
                        'bytes': path.stat().st_size, 'remote': remote}
    manifest[key] = {'repository': repo, 'revision': revision, 'license': license_, 'files': files}
(root / 'models.json').write_text(json.dumps(manifest, indent=2))
print(json.dumps(manifest))
