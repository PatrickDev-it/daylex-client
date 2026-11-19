"""Offline report consistency and artifact hashes; no model computation."""
import hashlib,json,tarfile
from pathlib import Path
R=Path(__file__).resolve().parent
load=lambda name:json.loads((R/name).read_text(encoding='utf-8'))
planned=load('planned.json'); rendered=load('rendered-evidence-verified.json')
baseline=load('passages-ready.json'); final=load('final-verification.json')
history=load('history-parity.json'); smoke=load('api-smoke-final.json')
with tarfile.open(R/'source-tested-retrieval.tar.gz') as archive:
    contract=archive.extractfile('paperagent_server/legal/query_plan.py').read()
checks={
 'same_external_dataset':planned['dataset_sha256']==baseline['dataset_sha256'],
 'frozen_planning_contract':hashlib.sha256(contract).hexdigest()==planned['contract_sha256'],
 'all_132_ids_unique':len({r['id'] for r in planned['rows']})==len(planned['rows'])==132,
 'all_132_rendered_ids':{r['id'] for r in planned['rows']}=={r['id'] for r in rendered['rows']},
 'retrieval_and_context_above_target':planned['summary']['recall@20']>=.95 and rendered['shown_recall']>=.95,
 'no_transport_degradation':planned['summary']['errors']==planned['summary']['degraded']==rendered['degraded']==0,
 'history_uniform_requests':history['equal_request_counts'],
 'base_tables_preserved':all(history['immutable_base_tables'].values()),
 'historical_boundary_64':len(history['boundary_checks'])==64 and all(r['no_evidence'] for r in history['boundary_checks']),
 'semantic_parity_48_domains':len(load('semantic-balanced-v2.json')['summary']['per_domain'])==48,
 'semantic_parity_eight_each':all(d['n']==8 for d in load('semantic-balanced-v2.json')['summary']['per_domain'].values()),
 'semantic_gate_not_passed':load('semantic-balanced-v2.json')['summary']['false_clear']>0,
 'api_smoke_three_completed':len(smoke['runs'])==3 and all(r['status_code']==200 and not r['errors'] for r in smoke['runs']),
 'final_state_verified':final['passed'] and all(final['checks'].values()),
 'production_held_off':final['restored']['production_held_off'],
}
artifacts={p.name:{'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}
           for p in sorted(R.iterdir()) if p.is_file() and p.name!='manifest-evidenze.json'}
source=R.parents[1]/'paper_agent_server'
runtime={row['path']:hashlib.sha256((source/row['path']).read_bytes()).hexdigest() for row in load('source-delta.json')}
checks['local_matches_installed']=all(runtime[row['path']]==row['after_sha256'] for row in load('source-delta.json'))
report={'checks':checks,'passed':all(checks.values()),'artifact_hashes':artifacts,'runtime_hashes':runtime,
        'deployment_unit_sha256':hashlib.sha256((source/'deploy/paperagent-retrieval.service').read_bytes()).hexdigest(),
        'scope':'public test artifacts only; credentials and private files excluded',
        'final_contract_differs_from_benchmark':'Only evidence character budget increased; original planned.json contract retained in source-tested-retrieval.tar.gz',
        'legal_qualification':False}
(R/'manifest-evidenze.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'checks':checks,'artifacts':len(artifacts),'passed':report['passed']},ensure_ascii=False,indent=2))
assert report['passed']
