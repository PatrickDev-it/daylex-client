import subprocess,time,json
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
py='/opt/paperagent/api/venv/bin/python'
while subprocess.run(['systemctl','is-active','--quiet','paperagent-rag-planned-eval']).returncode==0: time.sleep(10)
if not json.loads((R/'results/planned.json').read_text()).get('complete'):raise RuntimeError('planned evaluation incomplete')
for suite,output,orders in [('legacy','semantic-v2.json','2'),('balanced','semantic-balanced.json','1')]:
    if (R/'results'/output).exists():raise RuntimeError('existing results')
    subprocess.run([py,'-m','evals.semantic_judge','--url','http://127.0.0.1:8082',
        '--repeats','1','--concurrency','1','--orders',orders,'--suite',suite,'--output',str(R/'results'/output)],
        cwd=R/'source',check=True)
