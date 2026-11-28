"""Paired, equal-weight comparison. Raw runs stay immutable; one verifier grades both variants."""
import argparse
import json
import random
import statistics
from collections import Counter
from pathlib import Path

from daylex_server.client import Reply
from daylex_server.docsim import DocSim
from evals.q8_quality import (
    citation_integrity,
    content_checks,
    dump,
    original_document_checks,
    sha,
    shape_checks,
    tool_effect_checks,
    visible_content,
)


def regrade(root, variant, cases):
    path = root / variant / 'results.jsonl'
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate completed case')
    for row in rows:
        case = cases[row['id']]
        if 'checks' in row:
            reply = row['reply']
            answer = Reply(text=reply['text'], ui=reply.get('ui', [])).answer
            text = visible_content(case, answer, DocSim(row['document']))
            row['checks'].update(content_checks(case, text))
            created = any(t.get('name') == 'create_document' and t.get('result', {}).get('ok')
                          for t in reply.get('tools', []))
            row['checks'].update(original_document_checks(case, row.get('before'), row['document'], created))
            row['checks'].update(tool_effect_checks(case, ((t['name'], t['result']) for t in reply.get('tools', []))))
            row['checks'].update(shape_checks(case, row.get('before'), row['document']))
            if case['flow'] == 'citation':
                row['checks'].pop('evidence_emitted', None)
                row['checks']['citation_integrity'] = citation_integrity(case, row['reply']['evidence'])
            row['passed'] = all(row['checks'].values())
    dump(root / variant / 'graded.json', rows)
    return {r['id']: r for r in rows}


def compare(cases, baseline, candidate):
    expected = set(cases)
    complete = set(baseline) == set(candidate) == expected
    common = sorted(expected & set(baseline) & set(candidate))
    if not common:
        raise ValueError('No paired observations')
    improved = [k for k in common if candidate[k]['passed'] and not baseline[k]['passed']]
    regressed = [k for k in common if baseline[k]['passed'] and not candidate[k]['passed']]
    critical_regressions = [k for k in regressed if cases[k]['critical']]
    failed_base = sum(not baseline[k]['passed'] for k in common)
    failed_new = sum(not candidate[k]['passed'] for k in common)
    reduction = (failed_base - failed_new) / failed_base if failed_base else None
    axes = {}
    for axis in ('area', 'sector', 'flow'):
        axis_rows = {}
        for key in sorted({cases[k][axis] for k in common}):
            ids = [k for k in common if cases[k][axis] == key]
            b, c = (sum(data[k]['passed'] for k in ids) for data in (baseline, candidate))
            axis_rows[key] = {'n': len(ids), 'baseline_pass': b, 'candidate_pass': c, 'delta': (c - b) / len(ids)}
        axes[axis] = axis_rows
    rng = random.Random(20261104)
    deltas = [v['delta'] for v in axes['area'].values()]
    samples = sorted(statistics.mean(rng.choices(deltas, k=len(deltas))) for _ in range(20000))
    ci = [samples[500], samples[19499]]
    counts_balanced = complete and set(Counter(c['area'] for c in cases.values()).values()) == {12}
    counts_balanced &= set(Counter(c['sector'] for c in cases.values()).values()) == {24}
    gates = {'complete_pairs': complete, 'balanced': bool(counts_balanced),
             'relative_failed_task_reduction_at_least_20_percent': reduction is not None and reduction >= .2,
             'no_new_critical_regressions': not critical_regressions,
             'area_bootstrap_lower_bound_positive': ci[0] > 0,
             'no_area_regression': all(v['delta'] >= 0 for v in axes['area'].values()),
             'no_sector_regression': all(v['delta'] >= 0 for v in axes['sector'].values())}
    return {'paired_n': len(common), 'expected_n': len(cases), 'baseline_failed': failed_base,
            'candidate_failed': failed_new, 'relative_failure_reduction': reduction,
            'improved': improved, 'regressed': regressed, 'critical_regressions': critical_regressions,
            'axes': axes, 'area_cluster_bootstrap_95': ci,
            'uncertainty_limit': 'Synthetic shared workflow structures; descriptive interval, not population or legal certification.',
            'gates': gates, 'eligible_for_operational_validation': all(gates.values()),
            'automatic_promotion': False, 'professional_review': False, 'legal_gold': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--freeze-verifier', action='store_true')
    args = parser.parse_args()
    root = args.root
    verifier_paths = [Path(__file__), Path(__file__).with_name('q8_quality.py')]
    verifier_hashes = {p.name: sha(p) for p in verifier_paths}
    if args.freeze_verifier:
        target = root / 'verifier-manifest.json'
        if target.exists():
            raise FileExistsError(target)
        dump(target, {'hashes': verifier_hashes,
             'pilot': '12 baseline cases used only to debug table/money/citation validation; full comparison reruns all cases.',
             'raw_results_immutable': True, 'automatic_promotion': False,
             'gates': '384 pairs; equal axes; >=20% relative failed-task reduction; no critical/area/sector regressions; descriptive area bootstrap lower bound >0.'})
        print('VERIFIER_FROZEN', json.dumps(verifier_hashes))
        return
    frozen = json.loads((root / 'verifier-manifest.json').read_text())
    if frozen['hashes'] != verifier_hashes:
        raise ValueError('Verifier changed after freeze')
    manifest = json.loads((root / 'manifest.json').read_text())
    assert sha(root / 'cases.json') == manifest['cases_sha256']
    cases = {c['id']: c for c in json.loads((root / 'cases.json').read_text())}
    baseline, candidate = (regrade(root, v, cases) for v in ('baseline', 'candidate'))
    report = compare(cases, baseline, candidate)
    provenance = {v: json.loads((root / v / 'provenance.json').read_text()) for v in ('baseline', 'candidate')}
    shared = ('source', 'llmBuild', 'slots', 'ctxPerSlot', 'protocolVersion', 'languageBias', 'cases_sha256')
    report['same_api_and_context'] = all(provenance['baseline'].get(k) == provenance['candidate'].get(k) for k in shared)
    report['distinct_models'] = provenance['baseline']['runtime']['path'] != provenance['candidate']['runtime']['path']
    report['gates'].update(same_api_and_context=report['same_api_and_context'], distinct_models=report['distinct_models'])
    report['eligible_for_operational_validation'] = all(report['gates'].values())
    reference = regrade(root, 'q8-reference', cases)
    report['q8_reference'] = {'n': len(reference), 'passed': sum(r['passed'] for r in reference.values()),
                            'areas': dict(Counter(r['area'] for r in reference.values())),
                            'sectors': dict(Counter(r['sector'] for r in reference.values()))}
    report['evidence'] = {str(p.relative_to(root)): sha(p) for p in (
        root / 'cases.json', root / 'calibration-v2.txt', root / 'candidate.json',
        root / 'baseline/results.jsonl', root / 'candidate/results.jsonl', root / 'q8-reference/results.jsonl')}
    report['verifier_sha256'] = sha(Path(__file__))
    dump(root / 'comparison.json', report)
    print(json.dumps({k: v for k, v in report.items() if k not in ('axes', 'evidence', 'improved', 'regressed')}, indent=2))


if __name__ == '__main__':
    main()
