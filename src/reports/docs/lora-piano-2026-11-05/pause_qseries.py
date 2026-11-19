"""User-requested pause; preserve raw evidence and keep production held off."""
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path('/srv/paperagent/experiments/qseries-20261105')
sys.path.insert(0, str(ROOT))
from deploy import q8_lab as lab
from deploy import qseries_pipeline as pipeline

lab.configure(pipeline.RUN, 'paperagent-qseries')
pipeline.require_hold()
target = ROOT / 'user-pause.json'
if target.exists():
    raise RuntimeError('Pause already recorded; inspect rather than overwrite')
record = {'requested_at': time.time(), 'reason': 'User sets quantization comparison aside; requests fine-tuning, LoRA and activation-control planning.',
          'status': 'stopping', 'automatic_resume': False, 'partial_variants_not_ranked': True}
target.write_text(json.dumps(record, indent=2))
lab.stop('paperagent-qseries-scope-q5')
lab.stop(lab.name('pipeline'))
pipeline.finish()
pipeline.require_hold()
units = (*lab.LAB_UNITS, lab.name('guard'), lab.name('pipeline'), 'paperagent-qseries-scope-q5')
if any(lab.active(unit) for unit in units) or pipeline.PROTECTION.exists():
    raise RuntimeError('Pause cleanup incomplete')
rows = {}
for path in pipeline.RUN.glob('*/results.jsonl'):
    content = path.read_bytes()
    parsed = [json.loads(line) for line in content.splitlines(keepends=True) if line.endswith(b'\n')]
    rows[path.parent.name] = {'n': len(parsed), 'unique': len({r['id'] for r in parsed}),
                              'passed': sum(r['passed'] for r in parsed),
                              'raw_sha256': hashlib.sha256(content).hexdigest(),
                              'incomplete_tail': bool(content and not content.endswith(b'\n')),
                              'complete_suite': len(parsed) == 192}
record.update(status='paused_by_user', completed_at=time.time(), production_stays_off=True,
              temporary_protection_removed=True, variants=rows,
              restoration=json.loads((pipeline.RUN / 'restored.json').read_text()))
target.write_text(json.dumps(record, indent=2))
print(json.dumps(record), flush=True)
