"""Read-only final release, rollback, isolation and provenance checks on the dedicated server."""
import hashlib,json,pwd,sqlite3,subprocess,sys,urllib.request
from pathlib import Path
R=Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0,str(R/'source-final'))
from deploy.production_hold import held
from paperagent_server.config import deploy_env
from paperagent_server.legal.jobs import digest
new=json.loads((R/'results/history-generation.json').read_text())
db=Path('/opt/paperagent/legal/legal.sqlite')
checks={'production_held':held(),'database_digest':digest(db)==new['sha256']}
units=('paperagent-api','paperagent-llm','paperagent-rag-api','paperagent-rag-model','paperagent-rag-guard',
       'paperagent-retrieval-lab','paperagent-history-retrieval-lab','paperagent-rag-semantic-v3','paperagent-rag-semantic-eval')
states={u:subprocess.run(['systemctl','is-active',u],capture_output=True,text=True).stdout.strip() for u in units}
checks['production_and_lab_inactive']=all(v=='inactive' for v in states.values())
checks['protection_removed']=not Path('/etc/needrestart/conf.d/99-paperagent-rag-experiment.conf').exists()
restored=json.loads((R/'restored.json').read_text())
checks['configuration_unchanged']=not restored['config_drift']
with urllib.request.urlopen('http://127.0.0.1:8086/health') as response: health=json.load(response)
checks['matching_index']=health['release_id']==Path(new['path']).parent.name
with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as current,sqlite3.connect('file:'+str(R/'release-backup-consolidated/legal.sqlite')+'?mode=ro',uri=True) as old:
    checks['integrity']=current.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    counts={t:current.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('acts','articles','rulings','gaps','legal_versions')}
    for table in ('acts','articles','rulings','gaps'):
        checks['preserved_'+table]=sorted(current.execute('SELECT * FROM '+table).fetchall(),key=repr)==sorted(old.execute('SELECT * FROM '+table).fetchall(),key=repr)
    checks['preserved_prior_versions']={r[0] for r in old.execute('SELECT id FROM legal_versions')} <= {r[0] for r in current.execute('SELECT id FROM legal_versions')}
    coverage=current.execute('SELECT count(DISTINCT act),count(DISTINCT act||char(0)||num) FROM legal_versions').fetchone()
for row in json.loads((R/'source-delta.json').read_text()):
    checks['code_'+row['path']]=digest(Path('/opt/paperagent/api')/row['path'])==row['after_sha256']
identity=pwd.getpwnam('paperagent-api')
probe=subprocess.run(['/opt/paperagent/api/venv/bin/python','-c',
    "import sqlite3; c=sqlite3.connect('file:/opt/paperagent/legal/legal.sqlite?mode=ro',uri=True); assert c.execute('select count(*) from legal_versions').fetchone()[0]==211"],
    user=identity.pw_uid,group=identity.pw_gid,capture_output=True,text=True)
checks['runtime_user_reads_corpus']=probe.returncode==0
events=[json.loads(line) for line in (R/'results/release-events.jsonl').read_text().splitlines()]
checks['apply_rollback_apply']=[e['action'] for e in events[-3:]]==['apply','rollback','apply']
env=deploy_env()
feature_flags={k:env.get(k,'off') for k in ('LEGAL_QUERY_PLANNING','SEMANTIC_AUDIT_MODE')}
checks['semantic_not_enforcing']=feature_flags['SEMANTIC_AUDIT_MODE'] in ('off','shadow')
model=Path('/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf')
model_sha=digest(model)
checks['original_model_unchanged']=model_sha=='c0b7c3038681ed2e3040456c1dd45f9858b6c2290bed172c70388a94874f3eee'
report={'checks':checks,'passed':all(checks.values()),'states':states,'restored':restored,
        'health':health,'counts':counts,'temporal_acts':coverage[0],'temporal_articles':coverage[1],
        'db_sha256':digest(db),'model_sha256':model_sha,'feature_flags':feature_flags,
        'reviewed_generation':Path(new['path']).parent.name,'legal_qualification':False}
(R/'results/final-verification.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
assert report['passed']
