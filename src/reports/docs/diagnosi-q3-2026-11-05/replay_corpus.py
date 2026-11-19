"""Reuse frozen model plans to isolate a corpus/index change. No model inference."""
import hashlib
import json
import sys
from pathlib import Path

R = Path('/srv/paperagent/experiments/diagnosis-20261105')
sys.path.insert(0, str(R / 'source'))
from paperagent_server.legal import query_plan
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.legal.router import article_head
from paperagent_server.retrieval import LocalBackend
from evals.retrieval_baseline import FIXTURES

generation = json.loads((R / 'results/generation.json').read_text())
provider = LegalProvider(Library(generation['path']), backend=LocalBackend('http://127.0.0.1:8088'))
old = Path('/srv/paperagent/experiments/retrieval-20261105/results/planned.json')
questions = {c['id']: c['question'] for c in json.loads((FIXTURES / 'gold_cases.json').read_text())['cases']}
sets = {
    'balanced': [json.loads(line) for line in (R / 'results/guided-rows.jsonl').read_text().splitlines()],
    'regression': json.loads(old.read_text())['rows'],
}
reports = {}
for suite, cases in sets.items():
    output = R / 'results' / f'replay-{suite}.json'
    if output.exists():
        raise RuntimeError('immutable replay exists')
    rows = []
    for case in cases:
        question = case.get('question') or questions[case['id']]
        expected = case['expected'] if suite == 'regression' else [case['expected']]
        result, stats = query_plan.retrieve(provider, question, case['plan'])
        rendered = query_plan.render(provider, result)
        found = {(c.locator['act'], c.locator['num']): c for c in result.items}
        shown, complete, available = [], [], []
        for act, num in expected:
            article = provider.library.article(act, num)
            if article is None:
                continue
            available.append([act, num])
            header = article_head(article, dated=True)
            if rendered.startswith(header + '\n') or '\n\n' + header + '\n' in rendered:
                shown.append([act, num])
                if article.text in rendered:
                    complete.append([act, num])
        rows.append({'id': case['id'], 'expected': expected, 'available': available,
                     'found': [list(k) for k in found], 'shown': shown, 'full_text_shown': complete,
                     'recall': sum(tuple(e) in found for e in expected) / len(expected),
                     'shown_recall': len(shown) / len(expected), 'rendered': rendered,
                     'stats': stats, 'degraded': result.degraded})
    domains = {key: {'n': len(selected), 'recall': sum(r['recall'] for r in selected) / len(selected),
                     'shown_recall': sum(r['shown_recall'] for r in selected) / len(selected)}
               for key in sorted({r['id'].rsplit(':', 1)[0] for r in rows})
               if (selected := [r for r in rows if r['id'].rsplit(':', 1)[0] == key])} if suite == 'balanced' else {}
    report = {'n': len(rows), 'recall': sum(r['recall'] for r in rows) / len(rows),
              'shown_recall': sum(r['shown_recall'] for r in rows) / len(rows),
              'full_text_shown': sum(len(r['full_text_shown']) == len(r['expected']) for r in rows),
              'degraded': sum(bool(r['degraded']) for r in rows), 'domains': domains, 'rows': rows,
              'generation': generation['path'], 'input_plan_sha256': hashlib.sha256(
                  json.dumps([(c['id'], c['plan']) for c in cases], sort_keys=True).encode()).hexdigest(),
              'method': 'same_frozen_plans_new_corpus_no_new_inference', 'legal_qualification': False}
    report['technical_gate'] = report['shown_recall'] >= .95 and not report['degraded'] and all(
        d['shown_recall'] >= .9 for d in domains.values())
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    reports[suite] = {k: v for k, v in report.items() if k not in ('rows', 'domains')}
print(json.dumps(reports), flush=True)
