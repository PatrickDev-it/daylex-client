"""Frozen four-way retrieval ablation; public Caucus cases are regression data, not a blind legal gold."""
from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

from evals.harness import parser
from evals.multiarea_benchmark import quantiles
from evals.retrieval_baseline import FIXTURES, evaluate, ranking_metrics
from paperagent_server.kit.retrieval import LocalBackend
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider

MODES = ('bm25', 'dense', 'rrf', 'rerank')


def summarize(rows: list[dict]) -> dict:
    out = {}
    for mode in MODES:
        values = [r['modes'][mode] for r in rows]
        out[mode] = {f'{metric}@{k}': statistics.mean(v[f'k{k}'][metric] for v in values)
                     for k in (8, 20) for metric in ('recall', 'mrr', 'ndcg')}
        ms = quantiles([v['ms'] for v in values])
        out[mode].update(n=len(values), degraded=sum(bool(v['degraded']) for v in values),
                         zero_recall8=sum(v['k8']['recall'] == 0 for v in values),
                         p50_ms=ms['p50'], p95_ms=ms['p95'])
    return out


def main() -> None:
    options = parser(repeat=False)
    options.add_argument('--db', type=Path, required=True)
    options.add_argument('--output', type=Path, required=True)
    options.add_argument('--endpoint', default='http://127.0.0.1:8086')
    args = options.parse_args()
    library = Library(args.db)
    provider = LegalProvider(library, backend=LocalBackend(args.endpoint))
    corpus = json.loads((FIXTURES / 'gold_cases.json').read_text())
    rows = []
    for case in corpus['cases']:
        if not case.get('must_retrieve'):
            continue
        baseline = evaluate(library, case, 8)
        expected = {tuple(ref) for ref in baseline['expected']}
        record = {'id': case['id'], 'category': case['category'], 'expected': baseline['expected'],
                  'legacy_bm25': {key: baseline[key] for key in ('recall', 'mrr', 'ndcg', 'found')}, 'modes': {}}
        for mode in MODES:
            started = time.perf_counter()
            result = provider.retrieve(case['question'], limit=40, mode=mode)
            ms = (time.perf_counter() - started) * 1000
            found = [(r.locator['act'], r.locator['num']) for r in result.items]
            record['modes'][mode] = {'ms': ms, 'degraded': result.degraded, 'effective_mode': result.effective_mode,
                                     'found': found, **{f'k{k}': ranking_metrics(expected, found, k) for k in (8, 20)}}
        rows.append(record)
        args.output.write_text(json.dumps({'complete': False, 'rows': rows}, ensure_ascii=False))
        print(json.dumps({'completed': len(rows), 'case': case['id'], 'recall8': {
            mode: record['modes'][mode]['k8']['recall'] for mode in MODES}}), flush=True)
    with args.db.open('rb') as stream:
        db_sha = hashlib.file_digest(stream, 'sha256').hexdigest()
    categories = {key: summarize([r for r in rows if r['category'] == key])
                  for key in sorted({r['category'] for r in rows})}
    report = {'complete': True, 'legal_qualification': False, 'split': 'previously_seen_external_regression',
              'lexical_policy': 'neutral: no matter or act priority bonus',
              'legacy_bm25_recall8': statistics.mean(r['legacy_bm25']['recall'] for r in rows),
              'model_tuning_on_this_set': False, 'release_id': library.release_id(), 'db_sha256': db_sha,
              'dataset_sha256': hashlib.sha256((FIXTURES / 'gold_cases.json').read_bytes()).hexdigest(),
              'summary': summarize(rows), 'categories': categories, 'rows': rows,
              'macro_category_recall8': {mode: statistics.mean(c[mode]['recall@8'] for c in categories.values())
                                         for mode in MODES}}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report['summary'], indent=2))


if __name__ == '__main__':
    main()
