"""Replay frozen plans with the currently imported retrieval implementation and explicit corpus."""
import json
import time
from pathlib import Path

from paperagent_server.kit.retrieval import LocalBackend
from paperagent_server.legal import query_plan
from paperagent_server.legal.library import Library
from paperagent_server.legal.retrieval import LegalProvider
from paperagent_server.legal.router import article_head

from .guided_qualification import digest
from .multiarea_benchmark import quantiles
from .retrieval_baseline import FIXTURES


def main(db, inputs, output, *, endpoint):
    if output.exists():
        raise ValueError('immutable replay exists')
    library = Library(db)
    provider = LegalProvider(library, backend=LocalBackend(endpoint))
    questions = {c['id']: c['question'] for c in json.loads((FIXTURES / 'gold_cases.json').read_text())['cases']}
    cases = json.loads(inputs.read_text())['rows'] if inputs.suffix == '.json' else [
        json.loads(line) for line in inputs.read_text().splitlines()]
    rows = []
    for case in cases:
        question = case.get('question') or questions[case['id']]
        expected = case['expected'] if isinstance(case['expected'][0], list) else [case['expected']]
        started = time.monotonic()
        result, stats = query_plan.retrieve(provider, question, case['plan'])
        rendered = query_plan.render(provider, result)
        shown = []
        for act, num in expected:
            article = library.article(act, num)
            header = article_head(article, dated=True) if article else ''
            if header and (rendered.startswith(header + '\n') or '\n\n' + header + '\n' in rendered):
                shown.append([act, num])
        rows.append({'id': case['id'], 'expected': expected, 'shown': shown,
                     'recall': len(shown) / len(expected), 'degraded': result.degraded,
                     'seconds': time.monotonic() - started, 'stats': stats,
                     'found': [c.record() for c in result.items]})
    result = {'n': len(rows), 'recall': sum(r['recall'] for r in rows) / len(rows),
              'degraded': sum(bool(r['degraded']) for r in rows),
              'seconds': quantiles([r['seconds'] for r in rows]),
              'misses': [r['id'] for r in rows if r['recall'] < 1], 'rows': rows,
              'inputs_sha256': digest(inputs), 'db_sha256': digest(db),
              'contract_sha256': digest(Path(query_plan.__file__)), 'legal_qualification': False}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != 'rows'}), flush=True)


if __name__ == '__main__':
    from .harness import parser
    p = parser(repeat=False)
    p.add_argument('--db', type=Path, required=True)
    p.add_argument('--inputs', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--endpoint', required=True)
    args = p.parse_args()
    main(args.db, args.inputs, args.output, endpoint=args.endpoint)
