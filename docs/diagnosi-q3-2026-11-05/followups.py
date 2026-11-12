import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source'))
from deploy import q8_lab as lab

lab.configure(R, 'paperagent-diagnosis')
def progress(phase):
    lab.record('followups-progress', {'phase': phase, 'time': time.time()})

try:
    progress('waiting_causal')
    while lab.active(lab.name('eval')):
        time.sleep(5)
    causal = json.loads((R / 'results/causal-summary.json').read_text())
    assert all(s['n'] == 192 for s in causal['summaries'].values())
    progress('index_build')
    subprocess.run(['/opt/paperagent/retrieval/venv/bin/python', str(R / 'build_index.py')], check=True)
    expected = json.loads((R / 'index/manifest.json').read_text())['release_id']
    if lab.active(lab.name('retrieval')):
        raise RuntimeError('existing laboratory retrieval')
    lab.unit(lab.name('retrieval'), ['/opt/paperagent/retrieval/venv/bin/python', '-m',
        'paperagent_server.retrieval_runtime', '--root', '/opt/paperagent/retrieval', '--index', str(R / 'index'),
        '--threads', '4', '--port', '8088'], memory='3G', props=(
        'Requires=' + lab.name('guard') + '.service', 'WorkingDirectory=' + str(R / 'candidate'), 'CPUQuota=400%'))
    for attempt in range(90):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8088/health', timeout=3) as response:
                if json.load(response).get('release_id') == expected:
                    break
        except (OSError, ValueError):
            pass
        time.sleep(1)
    else:
        raise RuntimeError('retrieval not ready')
    progress('guided_baseline')
    subprocess.run([lab.PYTHON, '-m', 'evals.guided_qualification', str(R / 'results')], cwd=R / 'source', check=True)
    progress('corpus_replay')
    subprocess.run([lab.PYTHON, str(R / 'replay_corpus.py')], check=True)
    progress('complete')
except BaseException as exc:
    lab.record('followups-error', {'type': type(exc).__name__, 'message': str(exc)})
    lab.stop(lab.name('guard'))
    raise
