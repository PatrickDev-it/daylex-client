"""Model-planned retrieval on fixed external regression questions, without supplying answers."""
import asyncio
import hashlib
import json
import time
from pathlib import Path

import httpx

from daylex_server.kit.retrieval import LocalBackend
from daylex_server.legal import query_plan
from daylex_server.legal.library import Library
from daylex_server.legal.retrieval import LegalProvider

from .harness import parser
from .multiarea_benchmark import quantiles
from .retrieval_baseline import FIXTURES, evaluate, ranking_metrics


async def main():
    options=parser(repeat=False)
    options.add_argument('--db',type=Path,required=True)
    options.add_argument('--out',type=Path,required=True)
    options.add_argument('--model', default='qwen3.8-27b')
    options.add_argument('--model-url', default='http://127.0.0.1:8082')
    options.add_argument('--endpoint', default='http://127.0.0.1:8087')
    args=options.parse_args()
    if args.out.exists(): raise ValueError('immutable evaluation output already exists')
    library=Library(args.db)
    provider=LegalProvider(library,backend=LocalBackend(args.endpoint))
    cases=[c for c in json.loads((FIXTURES/'gold_cases.json').read_text())['cases'] if c.get('must_retrieve')]
    rows=[]
    async with httpx.AsyncClient(timeout=30) as client:
        for case in cases:
            started=time.monotonic()
            expected={tuple(r) for r in evaluate(library,case,20)['expected']}
            payload={'model':args.model,'messages':query_plan.messages(case['question']),
                     **query_plan.SAMPLING,'max_tokens':query_plan.MAX_TOKENS,'stream':False,
                     'chat_template_kwargs':{'enable_thinking':False},'cache_prompt':True,
                     'response_format':{'type':'json_schema','json_schema':{'schema':query_plan.SCHEMA}}}
            plan,error={},''
            try:
                response=await client.post(args.model_url.rstrip('/')+'/v1/chat/completions',json=payload)
                response.raise_for_status()
                raw=response.json()
                plan=query_plan.validate(json.loads(raw['choices'][0]['message']['content']))
                result,stats=query_plan.retrieve(provider,case['question'],plan,limit=40)
            except (httpx.HTTPError,ValueError,KeyError,IndexError) as exc:
                error=type(exc).__name__+': '+str(exc)
                result=provider.retrieve(case['question'],mode='dense',limit=40)
                stats={'fallback':True}
            found=[(r.locator['act'],r.locator['num']) for r in result.items]
            row={'id':case['id'],'category':case['category'],'plan':plan,'error':error,'stats':stats,
                 'found':found,'expected':sorted(expected),'seconds':time.monotonic()-started,
                 'degraded':result.degraded,'metrics':{str(k):ranking_metrics(expected,found,k) for k in (8,20)}}
            rows.append(row)
            args.out.write_text(json.dumps({'complete':False,'rows':rows},ensure_ascii=False))
            print(json.dumps({'completed':len(rows),'recall20':row['metrics']['20']['recall']}),flush=True)
    summary={f'recall@{k}':sum(r['metrics'][str(k)]['recall'] for r in rows)/len(rows) for k in (8,20)}
    summary.update(quantiles([r['seconds'] for r in rows]),n=len(rows),errors=sum(bool(r['error']) for r in rows),
                   degraded=sum(bool(r['degraded']) for r in rows))
    report={'complete':True,'summary':summary,'rows':rows,'legal_qualification':False,
            'split':'seen_external_regression','method':'original dense + generated plans','model':args.model,
            'dataset_sha256':hashlib.sha256((FIXTURES/'gold_cases.json').read_bytes()).hexdigest(),
            'contract_sha256':hashlib.sha256(Path(query_plan.__file__).read_bytes()).hexdigest()}
    args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(summary),flush=True)


if __name__=='__main__': asyncio.run(main())
