import subprocess,time,json
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
py='/opt/paperagent/api/venv/bin/python'
while subprocess.run(['systemctl','is-active','--quiet','paperagent-rag-semantic-eval']).returncode==0: time.sleep(10)
if not (R/'results/semantic-balanced.json').exists():raise RuntimeError('previous semantic evaluation incomplete')
for suite,output,orders in [('legacy','semantic-v3.json','2'),('balanced','semantic-balanced-v3.json','1')]:
    if (R/'results'/output).exists():raise RuntimeError('existing results')
    subprocess.run([py,'-m','evals.semantic_judge','--url','http://127.0.0.1:8082',
        '--repeats','1','--concurrency','1','--orders',orders,'--suite',suite,'--output',str(R/'results'/output)],
        cwd=R/'source-v3',check=True)
