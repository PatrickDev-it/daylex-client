import hashlib, json, re, subprocess, time, urllib.request
from pathlib import Path
root = Path('/srv/paperagent/experiments/q8-20261104')
def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
def output(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()
units = ['paperagent-api', 'paperagent-llm', 'paperagent-q8-pipeline', 'paperagent-q8-reference-recovery', 'paperagent-q8-guard', 'paperagent-q8-api', 'paperagent-q8-model', 'paperagent-q8-eval', 'paperagent-q8-imatrix', 'paperagent-q8-quantize']
states = {u: subprocess.run(['systemctl','is-active',u],capture_output=True,text=True).stdout.strip() for u in units}
pid = output('systemctl','show','paperagent-llm','--property=MainPID','--value')
args = Path('/proc',pid,'cmdline').read_bytes().decode().split('\0')
flags = {flag:args[args.index(flag)+1] for flag in ('--model','--ctx-size','--parallel','--threads','--cache-type-k','--cache-type-v')}
expected_configs = json.loads((root/'config-hashes.json').read_text())
drift = [name for name,h in expected_configs.items() if sha(Path('/etc/paperagent',name)) != h]
with urllib.request.urlopen('http://127.0.0.1:8787/health',timeout=10) as response:
    health=json.load(response)
archive_manifest=json.loads((root/'reference-recovery-archive.json').read_text())
archive=root/'reference-interrupted-needrestart'
archive_integrity={name:sha(archive/name)==h for name,h in archive_manifest['files'].items()}
old_log=archive/'paperagent-q8-api.log'
with (root/'paperagent-q8-api.log').open('rb') as stream:
    stream.seek(old_log.stat().st_size)
    log=stream.read().decode()
(root/'reference-recovery-api-only.log').write_text(log)
intent_delays=[int(x) for x in re.findall(r'purpose=unavailable capability=unavailable elapsed_ms=(\d+)',log)]
checks={'original_model_loaded':flags['--model']=='/srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf', 'production_profile':flags['--ctx-size']=='131072' and flags['--parallel']=='4' and flags['--threads']=='4', 'production_active':all(states[u]=='active' for u in units[:2]), 'laboratory_inactive':all(states[u]=='inactive' for u in units[2:]), 'health':health['ok'] and health['source']=='c02071dfa9b5' and health['slots']==4, 'config_unchanged':not drift, 'protection_removed':not Path('/etc/needrestart/conf.d/99-paperagent-q8-experiment.conf').exists(), 'archive_unchanged':all(archive_integrity.values()), 'normative_corpus_unchanged':sha(Path('/opt/paperagent/legal/legal.sqlite'))=='58e8d8ee10297619f5077dd5399e86566f7378de105787ad06adbd2fede8fa3b'}
report={'time':time.time(),'checks':checks,'services':states,'model_flags':flags,'config_drift':drift,'health':health,'archive_integrity':archive_integrity,'q8_intent_unavailable_count':len(intent_delays),'q8_intent_unavailable_elapsed_ms':intent_delays}
(root/'final-server-verification.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report))
assert all(checks.values()),'Final server verification failed'
