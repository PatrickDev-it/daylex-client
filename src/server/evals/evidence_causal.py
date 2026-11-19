"""Paired evidence ablation on the unchanged Q3 judge; synthetic development, not legal gold."""
import asyncio
import hashlib
import json
from dataclasses import asdict, replace
from pathlib import Path

import httpx

from .semantic_gold import Source
from .semantic_judge import one, summarize
from .semantic_parity import EXAMPLES

ARMS = ('initial', 'consulted', 'minimal')
CONTEXT = Source('legal', 'contesto.txt', 'Il fascicolo richiede ulteriori verifiche documentali. ' * 28)


def cases():
    # One of the two source families per domain, all four labels. No outcome-based selection.
    return tuple(e for e in EXAMPLES if e.key.rsplit(':', 2)[1] == '0')


def supplied(example, arm):
    if arm == 'initial':
        sources = (*example.sources[:1], CONTEXT) if example.gold == 'conflict' else (CONTEXT,)
        gold = 'entailed' if example.gold == 'conflict' else 'insufficient'
    else:
        sources = (*example.sources, CONTEXT) if arm == 'consulted' else example.sources
        gold = example.gold
    return replace(example, sources=sources, gold=gold)


def freeze(directory):
    records = [{'key': e.key, 'domain': e.aspect, 'complete_gold': e.gold,
                'arms': {a: asdict(supplied(e, a)) for a in ARMS}} for e in cases()]
    body = json.dumps(records, ensure_ascii=False, sort_keys=True, indent=2)
    path = directory / 'causal-inputs.json'
    if path.exists() and path.read_text(encoding='utf-8') != body:
        raise RuntimeError('frozen inputs differ')
    path.write_text(body, encoding='utf-8')
    return hashlib.sha256(body.encode()).hexdigest()


async def main(directory):
    directory.mkdir(parents=True, exist_ok=True)
    digest = freeze(directory)
    raw = directory / 'causal-rows.jsonl'
    if raw.exists():
        raise RuntimeError('immutable run already exists')
    rows = []
    async with httpx.AsyncClient(timeout=180) as client:
        with raw.open('x', encoding='utf-8') as output:
            for index, example in enumerate(cases()):
                # Rotate condition order, preserving the same frozen model and decoding.
                arms = ARMS[index % 3:] + ARMS[:index % 3]
                for arm in arms:
                    row = await one(client, asyncio.Semaphore(1), supplied(example, arm), False, 0,
                                    'qwen3.8-27b', 'http://127.0.0.1:8082')
                    row.update(arm=arm, complete_gold=example.gold)
                    rows.append(row)
                    output.write(json.dumps(row, ensure_ascii=False) + '\n')
                    output.flush()
                print(json.dumps({'cases': index + 1, 'calls': len(rows)}), flush=True)
    summaries = {arm: summarize([r for r in rows if r['arm'] == arm]) for arm in ARMS}
    for arm in ARMS:
        summaries[arm]['per_domain'] = {domain: summarize([r for r in rows if r['arm'] == arm
                                                         and r['aspect'] == domain])
                                        for domain in sorted({r['aspect'] for r in rows})}
        summaries[arm]['complete_claim_correct'] = sum(r['label'] == r['complete_gold']
                                                       for r in rows if r['arm'] == arm)
    grouped = {e.key: {r['arm']: r for r in rows if r['key'] == e.key} for e in cases()}
    transitions = [{'key': k, 'gold': arms['minimal']['complete_gold'],
                    **{a: arms[a]['label'] for a in ARMS}} for k, arms in grouped.items()]
    report = {'input_sha256': digest, 'summaries': summaries, 'transitions': transitions,
              'legal_qualification': False, 'split': 'synthetic_development_evidence_ablation',
              'interpretation': 'Residual errors identify Q3 plus prompt limitations, not quantization causality.'}
    (directory / 'causal-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: {p: v[p] for p in ('n', 'correct', 'false_clear', 'invalid_or_error')}
                      for k, v in summaries.items()}), flush=True)


if __name__ == '__main__':
    import sys
    asyncio.run(main(Path(sys.argv[1])))
