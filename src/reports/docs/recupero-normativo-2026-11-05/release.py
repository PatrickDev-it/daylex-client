"""Versioned local release/rollback while production is held off. Dedicated server/root only."""
import hashlib,json,os,shutil,subprocess,sys,time,urllib.request
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0,str(R/'source-final'))
from deploy.production_hold import held
from paperagent_server.legal.jobs import Jobs,atomic_write,digest
from paperagent_server.legal.pipeline import publish
from paperagent_server.legal.verify import verify
API=Path('/opt/paperagent/api')
RETRIEVAL=Path('/opt/paperagent/retrieval')
OVERRIDE=Path('/etc/systemd/system/paperagent-retrieval.service.d/40-rfc034.conf')
OLD_SHA='58e8d8ee10297619f5077dd5399e86566f7378de105787ad06adbd2fede8fa3b'
OLD_RELEASE='03e7ae31b200075a174522d7d1081bb4e4b1087b87f641024c63fa7b48fe1b0c'
NEW=json.loads((R/'results/history-generation.json').read_text())
DB=Path(NEW['path']);GENERATION=DB.parent.name
INDEX=RETRIEVAL/'generations'/GENERATION
OVERRIDE_TEXT='[Service]\nExecStart=\nExecStart=/opt/paperagent/retrieval/venv/bin/python -m paperagent_server.retrieval_runtime --root /opt/paperagent/retrieval --index '+str(INDEX)+' --threads 4 --port 8086\n'
BACKUP=R/'release-backup-consolidated'

def cmd(*args):return subprocess.run(args,check=True,capture_output=True,text=True)
def inactive():
    if not held():raise RuntimeError('production hold absent')
    for unit in ('paperagent-api','paperagent-llm'):
        if subprocess.run(['systemctl','is-active','--quiet',unit]).returncode==0:raise RuntimeError('production active')
def health(release):
    for _ in range(60):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8086/health',timeout=3) as response: data=json.load(response)
            if data.get('release_id')==release:return data
        except (OSError,ValueError):pass
        time.sleep(1)
    raise RuntimeError('retrieval health/release mismatch')
def write(path,data,mode=0o644,uid=0,gid=0):
    atomic_write(path,data);os.chmod(path,mode);os.chown(path,uid,gid)
def receipt(action,data):
    path=R/'results/release-events.jsonl'
    with path.open('a') as stream:stream.write(json.dumps({'action':action,'time':time.time(),**data})+'\n')

inactive()
if os.geteuid()!=0:raise RuntimeError('root required')
action=sys.argv[1]
changes=json.loads((R/'source-delta.json').read_text())
if action=='prepare':
    if BACKUP.exists():raise RuntimeError('backup already exists')
    rows=[]
    for row in changes:
        targets=[API/row['path']]
        if Path(row['path']).name in ('retrieval.py','retrieval_passages.py','retrieval_runtime.py') and '/legal/' not in row['path']:
            targets.append(RETRIEVAL/'src'/row['path'])
        candidate=R/'source-final'/row['path']
        if digest(candidate)!=row['after_sha256']:raise RuntimeError('candidate drift')
        for target in targets:
            actual=digest(target) if target.exists() else None
            if actual!=row['before_sha256']:raise RuntimeError('baseline drift: '+str(target))
            st=target.stat() if target.exists() else None
            rows.append({'target':str(target),'source':str(candidate),'before':actual,'after':row['after_sha256'],
                         'mode':st.st_mode&0o777 if st else 0o644,'uid':st.st_uid if st else 0,'gid':st.st_gid if st else 0})
    if OVERRIDE.exists() or digest(Path('/opt/paperagent/legal/legal.sqlite'))!=OLD_SHA:raise RuntimeError('release drift')
    verify(DB,DB.parent/'raw')
    manifest=json.loads((R/'history-index/manifest.json').read_text())
    if manifest['release_id']!=GENERATION:raise RuntimeError('index mismatch')
    for name,sha in manifest['files'].items():
        if digest(R/'history-index'/name)!=sha:raise RuntimeError('index corrupt')
    BACKUP.mkdir(mode=0o700)
    for i,row in enumerate(rows):
        row['backup']=str(BACKUP/str(i))
        if row['before']:shutil.copy2(row['target'],row['backup'])
    shutil.copy2('/opt/paperagent/legal/legal.sqlite',BACKUP/'legal.sqlite')
    (BACKUP/'files.json').write_text(json.dumps(rows,indent=2))
    INDEX.mkdir(parents=True,exist_ok=True)
    for name in ('vectors.npy','records.json','manifest.json'):
        if (INDEX/name).exists():
            if digest(INDEX/name)!=digest(R/'history-index'/name):raise RuntimeError('existing index differs')
        else:
            shutil.copyfile(R/'history-index'/name,INDEX/name)
        os.chmod(INDEX/name,0o644)
    os.chmod(INDEX,0o755)
    receipt('prepare',{'files':len(rows),'release_id':GENERATION})
elif action in ('apply','rollback'):
    rows=json.loads((BACKUP/'files.json').read_text())
    for row in rows:
        target=Path(row['target']);actual=digest(target) if target.exists() else None
        if actual not in (row['before'],row['after']):raise RuntimeError('external code drift')
    if OVERRIDE.exists() and OVERRIDE.read_text()!=OVERRIDE_TEXT:raise RuntimeError('external override drift')
    cmd('systemctl','stop','paperagent-retrieval')
    try:
        for row in rows:
            target=Path(row['target'])
            if action=='apply':write(target,Path(row['source']).read_bytes(),row['mode'],row['uid'],row['gid'])
            elif row['before']:write(target,Path(row['backup']).read_bytes(),row['mode'],row['uid'],row['gid'])
            else:target.unlink(missing_ok=True)
        if action=='apply':
            jobs=Jobs(R/'history')
            try:
                with jobs.writer(): result=publish(jobs,DB,Path('/opt/paperagent/legal/legal.sqlite'))
            finally:jobs.close()
            write(OVERRIDE,OVERRIDE_TEXT.encode())
            expected=GENERATION
        else:
            write(Path('/opt/paperagent/legal/legal.sqlite'),(BACKUP/'legal.sqlite').read_bytes())
            OVERRIDE.unlink(missing_ok=True)
            expected=OLD_RELEASE
        cmd('systemctl','daemon-reload');cmd('systemctl','start','paperagent-retrieval')
        checked=health(expected);inactive()
        receipt(action,{'release_id':expected,'db_sha256':digest(Path('/opt/paperagent/legal/legal.sqlite')),'health':checked})
        print(json.dumps({'action':action,'release_id':expected,'production_held_off':True}))
    except Exception as exc:
        receipt(action+'-failed',{'error':str(exc)})
        raise
else:raise ValueError('action')
