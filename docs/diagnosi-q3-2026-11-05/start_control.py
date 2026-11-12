import json
import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from deploy import q8_lab as lab
from paperagent_server.config import read_env_file
lab.configure(R, 'paperagent-diagnosis')
assert (R / 'results/load-four.json').exists() and not lab.active('paperagent-diagnosis-loadfour')
env = read_env_file(R / 'api-final.env')
env['LEGAL_QUERY_PLANNING'] = 'off'
path = R / 'api-control.env'
path.write_text(''.join(f'{k}={v}\n' for k, v in env.items()))
path.chmod(0o600)
lab.unit(lab.name('api'), [lab.PYTHON, str(R / 'observed_app.py')], memory='8G', props=(
    'EnvironmentFile=' + str(path), 'WorkingDirectory=' + str(R / 'candidate'),
    'Requires=' + lab.name('guard') + '.service'))
health = lab.wait_health(8788)
(R / 'results/control-health.json').write_text(json.dumps(health, indent=2))
lab.unit('paperagent-diagnosis-control', [lab.PYTHON, str(R / 'load_four.py'), 'off'], props=(
    'Requires=' + lab.name('guard') + '.service',))
