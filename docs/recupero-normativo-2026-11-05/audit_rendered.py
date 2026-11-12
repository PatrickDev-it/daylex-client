"""Audit the actual bounded evidence budget using recorded plans; no model calls."""
import json
import sys
from pathlib import Path
ROOT = Path('/srv/paperagent/experiments/retrieval-20261105')
sys.path.insert(0, str(ROOT / 'source-final'))
from paperagent_server.legal import query_plan
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.legal.router import article_head
from paperagent_server.retrieval import LocalBackend
from evals.retrieval_baseline import FIXTURES

generation = json.loads((ROOT/'results/history-generation.json').read_text())
provider = LegalProvider(Library(Path(generation['path'])), backend=LocalBackend('http://127.0.0.1:8088'))
questions = {c['id']: c['question'] for c in json.loads((FIXTURES/'gold_cases.json').read_text())['cases']}
prior = json.loads((ROOT/'results/planned.json').read_text())
def present(text,header):
    return text.startswith(header+'\n') or '\n\n'+header+'\n' in text

rows = []
curve = {size: [] for size in (5000,8000,12000,16000,24000)}
for row in prior['rows']:
    result, stats = query_plan.retrieve(provider, questions[row['id']], row['plan'], limit=20)
    rendered = query_plan.render(provider, result)
    expected = row['expected']
    for size in curve:
        selected = query_plan.render(provider,result,budget=size)
        curve[size].append(sum(bool((article:=provider.library.article(act,num)) and
            present(selected,article_head(article,dated=True))) for act,num in expected)/len(expected))
    found = {(c.locator['act'], c.locator['num']) for c in result.items}
    shown = []
    for act, num in expected:
        article = provider.library.article(act, num)
        if article and present(rendered,article_head(article, dated=True)):
            shown.append([act,num])
    rows.append({'id':row['id'],'expected':expected,'shown':shown,'rendered_chars':len(rendered),
                 'retrieved_recall':sum(tuple(t) in found for t in expected)/len(expected),
                 'shown_recall':len(shown)/len(expected),'degraded':result.degraded})
report = {'n':len(rows),'scope':'recorded_plans_replayed_new_corpus_no_new_inference',
          'budget_curve':{size:sum(scores)/len(scores) for size,scores in curve.items()},
          'recall20':sum(r['retrieved_recall'] for r in rows)/len(rows),
          'shown_recall':sum(r['shown_recall'] for r in rows)/len(rows),
          'degraded':sum(bool(r['degraded']) for r in rows),'rows':rows}
(ROOT/'results/rendered-evidence-final.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!='rows'}))
