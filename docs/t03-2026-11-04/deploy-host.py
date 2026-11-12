from pathlib import Path
import hashlib,tarfile,shutil,subprocess,json,urllib.request
stage=Path('/opt/paperagent/deploy-t03-20261104');stage.mkdir(exist_ok=True)
hashes={'deploy-source.tar.gz': '8997ff2096ee4c78d61d4e5f9de4b68ef59c5057ad145a6912b8630f408523b2', 'deploy-evals.tar.gz': '20c3348750be03f56f2ca24ba0228246cfe7b587527cc8cfa9561e2d3991d1e5', 'deploy-corpus-delta.tar.gz': '44464b44e04265df42f43aec3b0055d66a4f26be8bca0e52a9097d1b2b53f81b', 'deploy-jobs.tar.gz': 'bc2c592e144503c88f30ebb2603cf8d9167886fb8b3ba5a19bd707b49cff8643', 'rollout-api.sh': 'dc80e23d55e5bcdb90b84acd22c6679348326af1f59f5a012cffe3e438f4a353', 'rollout-legal.sh': '54e3528069d4c26dd4a7cf7f3d1b6684f11ba4a00c7f418572568b4034c8400e'}
for name,expected in hashes.items():
 source=Path('/tmp')/name
 assert hashlib.sha256(source.read_bytes()).hexdigest()==expected,name
 shutil.copy2(source,stage/name)
health=json.load(urllib.request.urlopen('http://127.0.0.1:8787/health'))
assert health['ok'] and not any(health[k] for k in ['activeRuns','generating','queued','inFlightRequests']),health
state=Path('/opt/paperagent/ingestion/t03-20261104');state.mkdir(exist_ok=True)
previous='c8b82bb838ec592311f6796042ff70a18a4ccb864374727c1e9585dfee70a653'
generation='03e7ae31b200075a174522d7d1081bb4e4b1087b87f641024c63fa7b48fe1b0c'
old=Path('/opt/paperagent/ingestion/t02-20261104/generations')/previous
shutil.copytree(old,state/'generations'/previous,dirs_exist_ok=True)
new=state/'generations'/generation
shutil.copytree(old/'raw',new/'raw',dirs_exist_ok=True)
with tarfile.open(stage/'deploy-corpus-delta.tar.gz') as tar:tar.extractall(new,filter='data')
with tarfile.open(stage/'deploy-jobs.tar.gz') as tar:tar.extractall(state,filter='data')
assert hashlib.sha256((new/'legal.sqlite').read_bytes()).hexdigest()=='58e8d8ee10297619f5077dd5399e86566f7378de105787ad06adbd2fede8fa3b'
evals=Path('/opt/paperagent/benchmarks/t03-20261104');evals.mkdir(exist_ok=True)
with tarfile.open(stage/'deploy-evals.tar.gz') as tar:tar.extractall(evals,filter='data')
for cmd in [['bash',str(stage/'rollout-api.sh'),str(stage/'deploy-source.tar.gz')],['bash',str(stage/'rollout-legal.sh'),str(state),generation]]:
 result=subprocess.run(cmd,capture_output=True,text=True)
 print(result.stdout,flush=True)
 if result.returncode:print(result.stderr);raise SystemExit(result.returncode)
print('T03 deployed',flush=True)
