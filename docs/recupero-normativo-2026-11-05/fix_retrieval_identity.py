"""Remove accidental dependency on the API's dynamically allocated Unix identity."""
from pathlib import Path
import json, subprocess
root=Path('/srv/paperagent/experiments/retrieval-20261105')
path=Path('/etc/systemd/system/paperagent-retrieval.service')
original=path.read_bytes()
backup=root/'retrieval-service-before-identity.conf'
if backup.exists():
    raise RuntimeError('identity migration already recorded')
if b'User=paperagent-api\nGroup=paperagent-api\n' not in original or b'DynamicUser=' in original:
    raise RuntimeError('unexpected unit configuration')
backup.write_bytes(original)
path.write_bytes(original.replace(b'Group=paperagent-api\n',b'Group=paperagent-api\nDynamicUser=yes\n'))
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','start','paperagent-retrieval'],check=True)
(root/'results/identity-fix.json').write_text(json.dumps({'diagnosis':'217/USER: retrieval relied on API DynamicUser while API is held off',
    'fix':'retrieval declares DynamicUser=yes independently; original User/Group and sandbox retained',
    'backup':str(backup)}))
