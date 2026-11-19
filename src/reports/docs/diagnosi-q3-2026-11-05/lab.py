from pathlib import Path
import sys

ROOT = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(ROOT / 'source'))
from deploy import q8_lab as lab

lab.configure(ROOT, 'paperagent-diagnosis')
PROTECTION = Path('/etc/needrestart/conf.d/99-paperagent-diagnosis-experiment.conf')
CONTENT = '$nrconf{override_rc}{qr(^paperagent-diagnosis-)} = 0;\n'
if sys.argv[1] == 'start':
    if lab.active(lab.name('model')) or lab.active(lab.name('guard')):
        raise RuntimeError('existing laboratory')
    lab.prepare()
    if PROTECTION.exists() and PROTECTION.read_text() != CONTENT:
        raise RuntimeError('foreign protection')
    PROTECTION.write_text(CONTENT)
    lab.offline(restore_command='/usr/bin/python3 ' + str(Path(__file__).resolve()) + ' restore')
    lab.model(lab.BASELINE, 999, 1, 32768)
elif sys.argv[1] == 'restore':
    lab.restore()
    lab.remove_owned_file(PROTECTION, CONTENT)
elif sys.argv[1] == 'finish':
    lab.stop(lab.name('guard'))
else:
    raise ValueError('action')
