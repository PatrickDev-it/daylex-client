"""Calibrate the actual Daylex model as an evidence-only whole-sentence judge, off the agent path."""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import httpx

from paperagent_server import semantic_review
from paperagent_server.semantic_review import LABELS, SYSTEM, prompt, schema, validate

from .harness import parser
from .semantic_gold import EXAMPLES, Example


def sources_for(example: Example) -> dict[str, str]:
    return {f's{i}': s.text for i, s in enumerate(example.sources)}


async def one(client: httpx.AsyncClient, sem: asyncio.Semaphore, example: Example,
              reverse: bool, repeat: int, model: str, url: str) -> dict[str, Any]:
    payload = {"model": model, "messages": [{"role": "system", "content": SYSTEM},
                                             {"role": "user", "content": prompt([example.claim], sources_for(example), reverse=reverse,
                                                  descriptions={f's{i}': f'{s.kind} | {s.name} | p. {s.page}'
                                                                for i, s in enumerate(example.sources)})}],
               "temperature": 0, "top_p": 1, "max_tokens": 320, "stream": False,
               "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True,
               "response_format": {"type": "json_schema", "json_schema": {"schema": schema([example.claim], sources_for(example))}}}
    async with sem:
        started = time.perf_counter()
        try:
            response = await client.post(url.rstrip("/") + "/v1/chat/completions", json=payload)
            response.raise_for_status()
            data = response.json()
            verdict = json.loads(data["choices"][0]["message"]["content"])
            labels, errors = validate(verdict, [example.claim], sources_for(example))
            return {"key": example.key, "aspect": example.aspect, "gold": example.gold,
                    "reverse": reverse, "repeat": repeat, "label": labels[0], "raw": verdict,
                    "quote_in_sources": not errors['invalidQuotes'], "validation": errors,
                    "seconds": round(time.perf_counter() - started, 3), "usage": data.get("usage") or {}}
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
            return {"key": example.key, "aspect": example.aspect, "gold": example.gold,
                    "reverse": reverse, "repeat": repeat, "label": "error", "error": str(exc),
                    "seconds": round(time.perf_counter() - started, 3)}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        matrix[str(row["gold"])][str(row["label"])] += 1
    valid = [r for r in rows if r["label"] in LABELS]
    times = sorted(float(r["seconds"]) for r in rows)
    grouped: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        label = str(row["label"])
        grouped[str(row["key"])].add(label)
    return {"n": len(rows), "valid": len(valid), "correct": sum(r["label"] == r["gold"] for r in valid),
            "accuracy": round(sum(r["label"] == r["gold"] for r in valid) / len(rows), 4) if rows else 0,
            "matrix": {k: dict(v) for k, v in matrix.items()},
            "invalid_or_error": len(rows) - len(valid),
            "false_clear": sum(r['label'] == 'entailed' and r['gold'] != 'entailed' for r in rows),
            "legal_qualification": False,
            "unstable_keys": [k for k, labels in grouped.items() if len(labels) > 1],
            "bad_quotes": [r["key"] for r in valid if not r["quote_in_sources"]],
            "false_block": sum(r["gold"] == "entailed" and r["label"] == "contradicted" for r in valid),
            "missed_contradictions": sum(r["gold"] == "contradicted" and r["label"] != "contradicted"
                                          for r in rows),
            "seconds_p50": round(statistics.median(times), 3) if times else 0,
            "seconds_p95": round(times[int(.95 * (len(times) - 1))], 3) if times else 0,
            "prompt_tokens": sum(int(r.get("usage", {}).get("prompt_tokens", 0)) for r in valid),
            "completion_tokens": sum(int(r.get("usage", {}).get("completion_tokens", 0)) for r in valid)}


async def main() -> None:
    options = parser(repeat=False)
    options.add_argument("--model", default="qwen3.8-27b")
    options.add_argument("--repeats", type=int, default=2)
    options.add_argument("--concurrency", type=int, default=4)
    options.add_argument("--output", type=Path, required=True)
    options.add_argument('--orders', type=int, choices=(1, 2), default=2)
    options.add_argument('--suite', choices=('legacy', 'balanced'), default='legacy')
    args = options.parse_args()
    if args.suite == 'balanced':
        from .semantic_parity import EXAMPLES as cases
    else:
        cases = EXAMPLES
    if args.output.exists():
        raise ValueError('immutable evaluation output already exists')
    sem = asyncio.Semaphore(args.concurrency)
    raw_path = args.output.with_suffix('.raw.jsonl')
    if raw_path.exists():
        raise ValueError('immutable raw output already exists')
    rows = []
    async with httpx.AsyncClient(timeout=180) as client:
        tasks = [asyncio.create_task(one(client, sem, example, reverse, repeat, args.model,
                     args.url or "http://127.0.0.1:8081"))
                 for example in cases for reverse in (False, True)[:args.orders] for repeat in range(args.repeats)]
        with raw_path.open('x', encoding='utf-8') as raw:
            for future in asyncio.as_completed(tasks):
                row = await future
                rows.append(row)
                raw.write(json.dumps(row, ensure_ascii=False) + '\n')
                raw.flush()
                if len(rows) % 25 == 0:
                    print(json.dumps({'completed': len(rows), 'total': len(tasks)}), flush=True)
    provenance = {'contract_sha256': hashlib.sha256(Path(semantic_review.__file__).read_bytes()).hexdigest(),
                  'dataset_sha256': hashlib.sha256(json.dumps([dataclasses.asdict(c) for c in cases],
                      sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                  'orders': args.orders, 'repeats': args.repeats, 'concurrency': args.concurrency,
                  'model': args.model, 'max_tokens': 320, 'sampling': {'temperature': 0, 'top_p': 1}}
    summary = summarize(rows)
    summary['per_domain'] = {key: summarize([r for r in rows if r['aspect'] == key])
                             for key in sorted({r['aspect'] for r in rows})}
    summary['technical_gate'] = (summary['accuracy'] >= .95 and not summary['false_clear']
                                 and summary['invalid_or_error'] / len(rows) <= .01)
    summary['suite'] = args.suite
    summary['split'] = 'synthetic_development_not_professional_gold'
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"summary": summary, "rows": rows, "provenance": provenance}, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
