"""Verify recorded engineering evidence; qualification and unmet targets remain explicit."""
import hashlib
import json
import math
from pathlib import Path
import statistics
import tarfile

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding='utf-8'))


def main():
    hashes = read('artifact-sha256.json')
    for name, expected in hashes.items():
        with (ROOT / name).open('rb') as stream:
            assert hashlib.file_digest(stream, 'sha256').hexdigest() == expected, name
    assert '694 passed, 1 warning' in (ROOT / 'pytest-final.txt').read_text(encoding='utf-8-sig')
    assert 'All checks passed!' in (ROOT / 'ruff-final.txt').read_text(encoding='utf-8-sig')
    source = read('source-final.json')
    live, runtime, host = read('api-verification-final.json'), read('runtime-final.json'), read('host-final.json')
    assert len(source) == 79 and source == live['files'] == runtime['worker_files']
    with tarfile.open(ROOT / 'deploy-source.tar.gz') as archive:
        for name, sha in source.items():
            assert hashlib.file_digest(archive.extractfile('paperagent_server/' + name), 'sha256').hexdigest() == sha
    assert host['health']['source'] == live['health']['source'] == 'f772a08e4056'
    assert host['health']['ok'] and not any(host['health'][k] for k in
                                          ('activeRuns', 'queued', 'generating', 'inFlightRequests'))
    assert all(v['ActiveState'] == 'active' for v in host['services'].values())
    assert host['corpus_counts'] == {'acts': 122, 'articles': 21064, 'rulings': 5099, 'legal_versions': 23}
    assert host['corpus_sha256'] == '58e8d8ee10297619f5077dd5399e86566f7378de105787ad06adbd2fede8fa3b'
    assert runtime['repeat_build']['unchanged'] and runtime['index_before'] == runtime['index_after']
    assert read('index_manifest.json')['chunks'] == runtime['health']['chunks'] == 41583
    assert read('index_manifest.json')['models'] == read('models_manifest.json')
    for name in ('conformance-local-final.json', 'conformance-host-final.json'):
        conformance = read(name)
        assert conformance['controls'] == conformance['passed'] == 1776
        assert conformance['professional_gold_cases'] == 0 and not conformance['legal_qualification']
        domains = conformance['domains']
        assert len(domains) == 48 and len({d['domain'] for d in domains}) == 48
        assert {axis: sum(d['axis'] == axis for d in domains) for axis in ('area', 'sector')} == {'area': 32, 'sector': 16}
        assert all(len(d['controls']) == 37 and d['weight'] == 1 / 48 and d['pass_rate'] == 1 for d in domains)
    assert set(live['auth'].values()) == {401}
    assert sum(row['requests'] for row in live['loads']) == 288
    assert all(row['degraded'] == 0 and all(r['code'] == 200 for r in row['rows']) for row in live['loads'])
    assert live['citation_smoke'] and live['private_deleted_and_foreign_refused']
    recovery = read('recovery-check.json')
    assert set(recovery['public_auth'].values()) == {401}
    assert recovery['fallback']['mode'] == 'bm25' and recovery['fallback']['reason'] == 'dense_backend_unavailable'
    assert recovery['env_backup_present_private'] and not recovery['rollback_executed']
    with tarfile.open(ROOT / 'rollback-source.tar.gz') as archive:
        for name, sha in recovery['backup_files'].items():
            assert hashlib.file_digest(archive.extractfile('paperagent_server/' + name), 'sha256').hexdigest() == sha
    ablation, decision = read('hybrid-initial.json'), read('profile-decision.json')
    assert ablation['complete'] and not ablation['legal_qualification'] and len(ablation['rows']) == 132
    assert ablation['db_sha256'] == host['corpus_sha256']
    for mode, values in ablation['summary'].items():
        for k in (8, 20):
            for metric in ('recall', 'mrr', 'ndcg'):
                actual = statistics.mean(r['modes'][mode][f'k{k}'][metric] for r in ablation['rows'])
                assert math.isclose(actual, values[f'{metric}@{k}'])
    assert decision['selected_default'] == 'dense' and decision['wins'] == 37 and decision['losses'] == 4
    assert decision['dense_recall8'] > decision['legacy_recall8']
    assert decision['dense_recall20'] < .95 and not decision['target_recall20_95_percent_met']
    optimized = read('profile-optimized.json')
    assert optimized['identical_rankings'] == 132 and optimized['degraded'] == 0
    assert all(row['identical_ranking'] and not row['degraded'] for row in optimized['rows'])
    smoke = read('agent-smoke-final.json')['cases']
    assert len(smoke) == 4 and all(c['done'] and c['ids_resolvable'] and c['audit_count'] and not c['errors'] for c in smoke)
    assert '15 settembre' in smoke[0]['text'] and 'non è verificata' in smoke[1]['text']
    assert '2946' in smoke[2]['text'] and '700' in smoke[3]['text'] and 'non saldato' in smoke[3]['text']
    dates = read('version-date-before-after.json')
    assert dates['before'][0]['status'] == 'unsupported' and dates['after'][0]['status'] == 'traceable'
    quote = read('semantic-invalid-quote-before-after.json')
    assert quote['before']['entailed'] == 1 and quote['after']['entailed'] == 0 and quote['after']['invalidQuotes'] == 1
    print(json.dumps({'engineering_checks_passed': True, 'tests': 694, 'equal_weight_controls': 1776,
                      'api_requests': 288, 'agent_smoke': '4/4', 'artifacts': len(hashes),
                      'recall20_target_met': False, 'legal_qualification': False,
                      'phase_quality_complete': False}, indent=2))


if __name__ == '__main__':
    main()
