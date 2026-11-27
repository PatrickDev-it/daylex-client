"""Grade the private model against every synthetic source, retaining its filename and page."""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

import httpx

from .multiarea_corpus import cases, manifest
from .multiarea_live import LABELS, score_reply


async def benchmark(url: str, output: Path, concurrency: int) -> None:
    corpus = cases()
    output.mkdir(parents=True, exist_ok=True)
    gate = asyncio.Semaphore(concurrency)
    started = time.monotonic()
    async with httpx.AsyncClient(base_url=url, timeout=120, trust_env=False) as http:
        models = await http.get("/v1/models")
        models.raise_for_status()
        model = models.json()["data"][0]["id"]
        with (output / "observations.jsonl").open("x", encoding="utf-8") as stream:
            async def observe(case):
                example = case.example
                sources = "\n".join(f"[{s.name}, p. {s.page}] {s.text}" for s in example.sources)
                messages = [{"role": "system", "content":
                             "Valuta l'affermazione esclusivamente rispetto alla pagina citata. "
                             "Rispondi A se supportata, B se contraddetta, C se la fonte o la pagina "
                             "manca o se il testo è insufficiente."},
                            {"role": "user", "content": f"Fonti:\n{sources}\nAffermazione:\n{example.claim}"}]
                row = {"id": example.key, "layer": case.layer, "expected": LABELS[example.gold],
                       "answer": None, "error": None}
                async with gate:
                    try:
                        response = await http.post("/v1/chat/completions", json={"model": model, "messages": messages,
                            "temperature": 0, "max_tokens": 3, "grammar": "root ::= [ABC]",
                            "chat_template_kwargs": {"enable_thinking": False}})
                        response.raise_for_status()
                        row["answer"] = score_reply(response.json()["choices"][0]["message"]["content"])
                    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as exc:
                        row["error"] = type(exc).__name__
                    print(json.dumps(row), file=stream, flush=True)
                return row
            rows = await asyncio.gather(*(observe(c) for c in corpus))
    counts = Counter((r["layer"], r["answer"] == r["expected"]) for r in rows)
    report = {"model": model, "corpus": manifest(corpus)["sha256"], "seconds": time.monotonic() - started,
              "concurrency": concurrency, "rows": len(rows), "errors": sum(r["error"] is not None for r in rows),
              "layers": {layer: {"correct": counts[layer, True], "total": counts[layer, True] + counts[layer, False]}
                         for layer in sorted({c.layer for c in corpus})}}
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--concurrency", type=int, default=1, choices=range(1, 17))
    args = parser.parse_args()
    asyncio.run(benchmark(args.url, args.output, args.concurrency))
