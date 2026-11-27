"""Paired dense/guided retrieval with equal domain counts and frozen questions."""
import asyncio
import hashlib
import json
import time
from collections import Counter
from pathlib import Path

import httpx

from daylex_server.kit.retrieval import LocalBackend
from daylex_server.legal import query_plan
from daylex_server.legal.library import Library
from daylex_server.legal.retrieval import LegalProvider
from daylex_server.legal.router import article_head

from .guided_cases import cases
from .multiarea_benchmark import quantiles

DB = Path('/opt/daylex/legal/legal.sqlite')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def freeze(directory, library, dataset=None):
    rows = []
    for case in dataset if dataset is not None else cases():
        article = library.article(*case['expected'])
        rows.append({**case, 'available': bool(article), 'target_text': article.text if article else None,
                     'target_header': article_head(article, dated=True) if article else None})
    body = json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=2)
    path = directory / 'guided-inputs.json'
    if path.exists() and path.read_text(encoding='utf-8') != body:
        raise RuntimeError('frozen inputs changed')
    path.write_text(body, encoding='utf-8')
    return rows, hashlib.sha256(body.encode()).hexdigest()


def scores(rows):
    return {'n': len(rows), 'available': sum(r['available'] for r in rows),
            'dense_found': sum(r['dense_found'] for r in rows),
            'guided_found': sum(r['guided_found'] for r in rows),
            'shown': sum(r['shown'] for r in rows),
            'regressions': sum(r['dense_found'] and not r['guided_found'] for r in rows),
            'error': sum(bool(r['error']) for r in rows),
            'degraded': sum(bool(r['degraded']) for r in rows),
            'planning_seconds': quantiles([r['planning_seconds'] for r in rows]),
            'guided_retrieval_seconds': quantiles([r['retrieval_seconds'] for r in rows])}


async def main(directory, prepare_only=False, *, db=DB, endpoint='http://127.0.0.1:8086', dataset=None,
               model_url='http://127.0.0.1:8082', model='qwen3.8-27b'):
    directory.mkdir(parents=True, exist_ok=True)
    library = Library(db)
    dataset, input_sha = freeze(directory, library, dataset)
    db_sha = digest(db)
    if prepare_only:
        print(json.dumps({'n': len(dataset), 'available': sum(c['available'] for c in dataset),
                          'missing': [c['id'] for c in dataset if not c['available']], 'input_sha256': input_sha}))
        return
    provider = LegalProvider(library, backend=LocalBackend(endpoint))
    rows = []
    with (directory / 'guided-rows.jsonl').open('x', encoding='utf-8') as output:
        async with httpx.AsyncClient(timeout=30) as client:
            for case in dataset:
                dense = provider.retrieve(case['question'], mode='dense', limit=20)
                expected = tuple(case['expected'])
                started = time.monotonic()
                error, raw, plan = '', {}, {}
                try:
                    response = await client.post(model_url.rstrip('/') + '/v1/chat/completions', json={
                        'model': model, 'messages': query_plan.messages(case['question']),
                        **query_plan.SAMPLING, 'max_tokens': query_plan.MAX_TOKENS, 'stream': False,
                        'chat_template_kwargs': {'enable_thinking': False}, 'cache_prompt': True,
                        'response_format': {'type': 'json_schema', 'json_schema': {'schema': query_plan.SCHEMA}}})
                    response.raise_for_status()
                    raw = response.json()
                    plan = query_plan.validate(json.loads(raw['choices'][0]['message']['content']))
                except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
                    error = type(exc).__name__ + ': ' + str(exc)
                planning_seconds = time.monotonic() - started
                started = time.monotonic()
                guided, stats = query_plan.retrieve(provider, case['question'], plan) if not error else (dense, {})
                rendered = query_plan.render(provider, guided)
                header = case['target_header']
                row = {k: v for k, v in case.items() if k not in ('target_text', 'target_header')}
                row.update(dense_found=expected in {(c.locator['act'], c.locator['num']) for c in dense.items},
                           guided_found=expected in {(c.locator['act'], c.locator['num']) for c in guided.items},
                           shown=bool(header and (rendered.startswith(header + '\n') or '\n\n' + header + '\n' in rendered)),
                           found=[dict(c.locator) for c in guided.items], plan=plan, raw=raw, stats=stats, error=error,
                           degraded=guided.degraded or dense.degraded, rendered=rendered,
                           planning_seconds=planning_seconds, retrieval_seconds=time.monotonic() - started)
                rows.append(row)
                output.write(json.dumps(row, ensure_ascii=False) + '\n')
                output.flush()
                print(json.dumps({'n': len(rows), 'id': case['id'], 'dense': row['dense_found'],
                                  'guided': row['guided_found'], 'shown': row['shown']}), flush=True)
    domains = {key: scores([r for r in rows if f"{r['axis']}:{r['domain']}" == key])
               for key in sorted({f"{r['axis']}:{r['domain']}" for r in rows})}
    summary = scores(rows)
    report = {'model': model, 'input_sha256': input_sha, 'db_sha256': db_sha, 'db_unchanged': db_sha == digest(db),
              'query_contract_sha256': digest(Path(query_plan.__file__)),
              'summary': summary, 'domains': domains, 'legal_qualification': False,
              'split': 'new_authored_development_not_professional_gold',
              'equal_counts': dict(Counter(f"{r['axis']}:{r['domain']}" for r in rows)),
              'technical_gate': summary['shown'] / len(rows) >= .95 and not summary['error']
              and not summary['degraded'] and all(d['shown'] / d['n'] >= .90 for d in domains.values())}
    (directory / 'guided-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary), flush=True)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--model-url', default='http://127.0.0.1:8082')
    parser.add_argument('--model', default='qwen3.8-27b')
    parser.add_argument('--endpoint', default='http://127.0.0.1:8086')
    args = parser.parse_args()
    asyncio.run(main(args.directory, args.prepare, model_url=args.model_url,
                     model=args.model, endpoint=args.endpoint))
