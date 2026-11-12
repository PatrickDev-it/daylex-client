"""Predeclared ranking alternatives; frozen plans, equal counts, all failures retained."""
import json
import sys
import time
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source'))
from paperagent_server.legal import query_plan
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.legal.router import article_head
from paperagent_server.retrieval import LocalBackend
from evals.multiarea_benchmark import quantiles
from evals.retrieval_baseline import FIXTURES


class Alternative(LegalProvider):
    def __init__(self, *args, original, variant, **kwargs):
        super().__init__(*args, **kwargs)
        self.original, self.variant = original, variant

    def retrieve(self, query, *, limit=5, mode=''):
        chosen = 'dense'
        if self.variant == 'all_rrf' or query != self.original:
            chosen = 'bm25' if self.variant == 'rewrite_bm25' else 'rrf'
        return super().retrieve(query, limit=limit, mode=chosen)


generation = json.loads((R / 'results/generation.json').read_text())
library = Library(generation['path'])
backend = LocalBackend('http://127.0.0.1:8088')
balanced = [json.loads(line) for line in (R / 'results/guided-rows.jsonl').read_text().splitlines()]
old = json.loads(Path('/srv/paperagent/experiments/retrieval-20261105/results/planned.json').read_text())['rows']
questions = {c['id']: c['question'] for c in json.loads((FIXTURES / 'gold_cases.json').read_text())['cases']}
assert len(balanced) == 96 and len(old) == 132
output = R / 'results/ranking-ablation.json'
if output.exists():
    raise RuntimeError('immutable alternatives already measured')
reports = {}
for variant in ('rewrite_rrf', 'rewrite_bm25', 'all_rrf'):
    reports[variant] = {}
    for suite, dataset in (('balanced', balanced), ('regression', old)):
        rows = []
        for case in dataset:
            question = case.get('question') or questions[case['id']]
            expected = case['expected'] if suite == 'regression' else [case['expected']]
            provider = Alternative(library, backend=backend, original=question, variant=variant)
            started = time.monotonic()
            result, stats = query_plan.retrieve(provider, question, case['plan'])
            rendered = query_plan.render(provider, result)
            shown = 0
            for act, num in expected:
                article = library.article(act, num)
                header = article_head(article, dated=True) if article else ''
                shown += bool(header and (rendered.startswith(header + '\n') or '\n\n' + header + '\n' in rendered))
            rows.append({'id': case['id'], 'shown_recall': shown / len(expected), 'degraded': result.degraded,
                         'seconds': time.monotonic() - started,
                         'found': [[c.locator['act'], c.locator['num']] for c in result.items]})
        domains = {key: sum(r['shown_recall'] for r in rows if r['id'].rsplit(':', 1)[0] == key) / 2
                   for key in {r['id'].rsplit(':', 1)[0] for r in rows}} if suite == 'balanced' else {}
        summary = {'n': len(rows), 'shown_recall': sum(r['shown_recall'] for r in rows) / len(rows),
                   'domains': domains, 'degraded': sum(bool(r['degraded']) for r in rows),
                   'seconds': quantiles([r['seconds'] for r in rows]),
                   'misses': [r['id'] for r in rows if r['shown_recall'] < 1]}
        summary['technical_gate'] = summary['shown_recall'] >= .95 and not summary['degraded'] and all(
            value >= .9 for value in domains.values())
        reports[variant][suite] = {'summary': summary, 'rows': rows}
        print(json.dumps({'variant': variant, 'suite': suite, **summary}), flush=True)
output.write_text(json.dumps(reports, ensure_ascii=False, indent=2))
