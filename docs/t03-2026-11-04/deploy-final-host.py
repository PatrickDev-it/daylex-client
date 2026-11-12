import hashlib,shutil,subprocess,json,urllib.request
from pathlib import Path
p=Path('/tmp/t03-final-source.tar.gz')
assert hashlib.sha256(p.read_bytes()).hexdigest()=='b13754fa1c7c4b5396181c92ee309535019eba595c4d879c3719924f52fa6bc9'
h=json.load(urllib.request.urlopen('http://127.0.0.1:8787/health'))
assert h['activeRuns']==h['queued']==h['generating']==0
stage=Path('/opt/paperagent/deploy-t03-20261104')
shutil.copyfile(p,stage/'source-final.tar.gz')
r=subprocess.run(['bash',str(stage/'rollout-api.sh'),str(stage/'source-final.tar.gz')],capture_output=True,text=True)
print(r.stdout);print(r.stderr);raise SystemExit(r.returncode)
