"""Audit the seven equal screening sets; screening alone never authorizes promotion."""
import argparse
import json
import statistics
from collections import Counter

from evals.q8_compare import compare, regrade
from evals.q8_quality import dump, sha


def percentile(values, fraction):
    ordered = sorted(values)
    point = (len(ordered) - 1) * fraction
    lo = int(point)
    hi = min(lo + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (point - lo)


def analyze(root, plan):
    cases = {c['id']: c for c in json.loads((root / 'cases.json').read_text())}
    if len(cases) != 192 or sha(root / 'cases.json') != plan['stages']['screening']['cases_sha256']:
        raise ValueError('Unexpected screening suite')
    for axis, expected_count, count in (('area', 32, 6), ('sector', 16, 12), ('flow', 12, 16)):
        counts = Counter(c[axis] for c in cases.values())
        if len(counts) != expected_count or set(counts.values()) != {count}:
            raise ValueError('Unbalanced ' + axis)
    summaries, comparisons = {}, {}
    baseline = None
    for model in plan['models']:
        variant = model['variant']
        rows = regrade(root, variant, cases)
        if set(rows) != set(cases):
            raise ValueError('Missing cases: ' + variant)
        provenance = json.loads((root / variant / 'provenance.json').read_text())
        if (provenance['verifier_sha256'] != plan['verifier_sha256']
                or provenance['cases_sha256'] != plan['stages']['screening']['cases_sha256']
                or provenance['runtime']['path'] != model['path']):
            raise ValueError('Provenance mismatch: ' + variant)
        if any(r['verifier_sha256'] != plan['verifier_sha256'] for r in rows.values()):
            raise ValueError('Mixed verifier versions')
        times = [r['seconds'] for r in rows.values()]
        passed_times = [r['seconds'] for r in rows.values() if r['passed']]
        summaries[variant] = {'n': len(rows), 'passed': sum(r['passed'] for r in rows.values()),
                              'raw_sha256': sha(root / variant / 'results.jsonl'),
                              'median_seconds_all_outcomes': statistics.median(times),
                              'p95_seconds_all_outcomes': percentile(times, .95),
                              'median_seconds_passed': statistics.median(passed_times) if passed_times else None,
                              'exceptions': dict(Counter(r.get('exception', '').split(':')[0] for r in rows.values() if 'exception' in r)),
                              'axes': {axis: {key: {'n': sum(r[axis] == key for r in rows.values()),
                                                   'passed': sum(r['passed'] and r[axis] == key for r in rows.values())}
                                             for key in sorted({c[axis] for c in cases.values()})}
                                       for axis in ('area', 'sector', 'flow')}}
        if baseline is None:
            baseline = rows
        else:
            result = compare(cases, baseline, rows)
            # The old comparator requires the full 384-case suite; retain that requirement explicitly.
            result['gates']['full_384_suite_required'] = result['gates'].pop('balanced')
            result['gates']['screening_parity_verified'] = True
            result['eligible_for_operational_validation'] = False
            result['screening_only'] = True
            comparisons[variant] = result
    output = {'screening_cases': 192, 'variants': summaries, 'paired_vs_original': comparisons,
              'automatic_promotion': False, 'promotion_eligible': False, 'professional_review': False,
              'limitations': ['Known synthetic regression suite; not unseen legal gold.',
                              'Equal area/sector margins, not all area-sector intersections.',
                              'API timeouts remain unchanged; operational score does not isolate intrinsic model ability.',
                              'Single seed, optimized offload under one hardware budget; confirm finalists on full suite and independent holdout.']}
    dump(root / 'comparison.json', output)
    print(json.dumps({k: {'n': v['n'], 'passed': v['passed']} for k, v in summaries.items()}), flush=True)
    return output


if __name__ == '__main__':
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--plan', type=Path, required=True)
    args = parser.parse_args()
    analyze(args.root, json.loads(args.plan.read_text()))
