"""Archive the first failed observability pilot; no quality results exist or change."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path('/srv/paperagent/experiments/qseries-20261105')
RUN = ROOT / 'comparativo/screening'
DEST = ROOT / 'validation-attempt-001-logging'
for suffix in ('validation', 'pipeline', 'guard', 'model', 'api', 'eval'):
    if subprocess.run(['systemctl', 'is-active', '--quiet', 'paperagent-qseries-' + suffix]).returncode == 0:
        raise RuntimeError('Active experiment must not be archived')
if list(RUN.glob('*/results.jsonl')) or DEST.exists():
    raise RuntimeError('Unexpected results or existing archive')
if Path('/etc/needrestart/conf.d/99-paperagent-qseries-experiment.conf').exists():
    raise RuntimeError('Restoration not complete')
DEST.mkdir(mode=0o700)
shutil.copytree(ROOT / 'deploy', DEST / 'deploy')
shutil.move(ROOT / 'execution-manifest.json', DEST / 'execution-manifest.json')
names = ('validate.log', 'validate-error.json', 'progress.json', 'restored.json', 'restoration-probe.json',
         'offline.json', 'current-model.json', 'memory-original-iq3.json', 'memory-probes',
         'paperagent-qseries-model.log', 'paperagent-qseries-guard.log')
for name in names:
    path = RUN / name
    if path.exists():
        shutil.move(path, DEST / name)
hashes = {str(p.relative_to(DEST)): hashlib.sha256(p.read_bytes()).hexdigest()
          for p in DEST.rglob('*') if p.is_file()}
(DEST / 'archive-manifest.json').write_text(json.dumps({
    'reason': 'Runtime maps core INFO to TRACE verbosity4; default3 omitted offloaded-layer evidence.',
    'memory_checks_except_layer_observation_passed': True, 'quality_cases_run': 0, 'files': hashes}, indent=2))
print('ARCHIVED', str(DEST), len(hashes))
