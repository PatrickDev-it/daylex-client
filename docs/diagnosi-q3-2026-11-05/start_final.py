import sys
from pathlib import Path
R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'candidate'))
from deploy import q8_lab as lab
lab.configure(R, 'paperagent-diagnosis')
assert (R / 'results/load-four-final.json').exists() and not lab.active('paperagent-diagnosis-final')
assert not (R / 'results/load-four-accepted.json').exists()
lab.unit(lab.name('api'), [lab.PYTHON, str(R / 'observed_app.py')], memory='8G', props=(
    'EnvironmentFile=' + str(R / 'api-final.env'), 'WorkingDirectory=' + str(R / 'candidate'),
    'Requires=' + lab.name('guard') + '.service'))
lab.wait_health(8788)
lab.unit('paperagent-diagnosis-accepted', [lab.PYTHON, str(R / 'load_four.py'), 'accepted'], props=(
    'Requires=' + lab.name('guard') + '.service',))
