"""Balanced API baseline: supplied-text entailment, not retrieval or legal correctness.

Raw results are appended immediately so an interruption cannot erase completed observations.
Uses the production API client; credentials remain on the host running the benchmark.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections import Counter
from pathlib import Path

import httpx

from paperagent_server import client as agent
from paperagent_server.protocol import HEALTH_PATH

from .harness import parser
from .legal_domains import DOMAINS
from .multiarea_benchmark import quantiles, runtime_manifest
from .multiarea_corpus import cases, manifest

LABELS = {"entailed": "A", "contradicted": "B", "insufficient": "C"}


def score_reply(text: str) -> str | None:
    # No substring/negation heuristic that would turn an explanation into a false pass.
    match = re.fullmatch(r"\s*([ABC])[.)]?\s*", text)
    return match[1] if match else None


def summarize(rows: list[dict], seconds: float) -> dict:
    correct = sum(r["correct"] for r in rows)
    domains = []
    for d in DOMAINS:
        group = [r for r in rows if (r["axis"], r["domain"]) == (d.axis, d.key)]
        domains.append({"axis": d.axis, "domain": d.key, "n": len(group),
                        "correct": sum(r["correct"] for r in group),
                        "accuracy": sum(r["correct"] for r in group) / len(group) if group else None})
    return {"n": len(rows), "wall_seconds": seconds, "correct": correct,
            "completed": sum(r["completed"] for r in rows), "ungraded": sum(r["label"] is None for r in rows),
            "format_violations_completed": sum(r["completed"] and r["label"] is None for r in rows),
            "wrong_labels": sum(r["label"] is not None and r["label"] != LABELS[r["gold"]] for r in rows),
            "error_runs": sum(bool(r["errors"]) for r in rows),
            "requests_per_minute": 60 * len(rows) / seconds if seconds else None,
            "completed_requests_per_minute": 60 * sum(r["completed"] for r in rows) / seconds if seconds else None,
            "correct_tasks_per_minute": 60 * correct / seconds if seconds else None,
            "latency_seconds_all": quantiles([r["seconds"] for r in rows]),
            "latency_seconds_completed": quantiles([r["seconds"] for r in rows if r["completed"]]),
            "latency_seconds_failed": quantiles([r["seconds"] for r in rows if not r["completed"]]),
            "first_text_seconds": quantiles([r["first_text"] for r in rows if r["first_text"] is not None]),
            "matrix": {label: dict(Counter(r["label"] or "ungraded" for r in rows if r["gold"] == label))
                       for label in LABELS}, "domains": domains,
            "legal_qualification": False, "scope": "synthetic supplied-text attribution; no RAG, no legal advice"}


async def main(args) -> None:
    selected = [c for c in cases() if c.layer == "semantic" and (args.split == "all" or c.split == args.split)]
    if args.limit:
        selected = selected[:args.limit]  # explicitly a smoke test; never report balanced coverage
    folder = args.output
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / "live-rows.jsonl"
    if raw.exists():
        raise SystemExit("output already contains a run; choose a fresh folder")
    report = {"runtime": runtime_manifest(), "dataset_sha256": manifest(cases())["sha256"],
              "split": args.split, "balanced_selection": not bool(args.limit), "batches": []}
    async with agent.connect(args.url, args.token_file) as http:
        health = (await http.get(HEALTH_PATH)).json()
        if not health.get("ok") or any(health.get(k, 0) for k in ("activeRuns", "queued", "generating")):
            raise SystemExit("API unhealthy or busy before benchmark")
        report["health_before"] = health
        (folder / "live.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        for concurrency in args.concurrency:
            sem = asyncio.Semaphore(concurrency)
            rows = []

            async def run(case, sem=sem, rows=rows, concurrency=concurrency):
                async with sem:
                    started = time.perf_counter()
                    claim = case.example.claim.rsplit(" [", 1)[0]
                    prompt = ("Verifica questa sintesi per lo studio usando esclusivamente la fonte sintetica fornita. "
                              "Non creare documenti e non cercare fonti esterne. Rispondi con una sola lettera: "
                              "A se la sintesi è supportata; B se è contraddetta; C se le informazioni non bastano.\n"
                              f"FONTE:\n{case.example.sources[0].text}\nSINTESI:\n{claim}")
                    row = {"key": case.example.key, "domain": case.domain, "axis": case.axis,
                           "family": case.family, "gold": case.example.gold, "concurrency": concurrency,
                           "correct": False, "completed": False, "label": None, "errors": [],
                           "first_text": None, "reply": "", "tools": []}
                    try:
                        reply = await asyncio.wait_for(agent.run(http, agent.body(
                            "bench-multiarea-" + uuid.uuid4().hex, prompt),
                            agent.refuse("Il benchmark richiede solo una risposta testuale.")), timeout=args.timeout)
                        done = next((event for _, event in reply.timeline if event["type"] == "done"), None)
                        row.update(reply=reply.text, first_text=reply.first_text, errors=reply.errors,
                                   status_code=reply.status_code, tools=[t.name for t in reply.tools], done=done,
                                   completed=done is not None and not reply.errors and reply.status_code == 200,
                                   label=score_reply(reply.text))
                        row["correct"] = (row["completed"] and not reply.tools
                                          and row["label"] == LABELS[case.example.gold])
                    except (TimeoutError, OSError, httpx.HTTPError, ValueError) as exc:
                        row["errors"] = [type(exc).__name__]
                    row["seconds"] = time.perf_counter() - started
                    rows.append(row)
                    with raw.open("a", encoding="utf-8") as stream:
                        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    if len(rows) % 12 == 0:
                        print(json.dumps({"concurrency": concurrency, "completed_observations": len(rows),
                                          "total": len(selected)}), flush=True)

            started = time.perf_counter()
            await asyncio.gather(*(run(case) for case in selected))
            report["batches"].append({"concurrency": concurrency, **summarize(rows, time.perf_counter() - started)})
            report["health_after"] = (await http.get(HEALTH_PATH)).json()
            report["same_api_source"] = report["health_after"].get("source") == health.get("source")
            (folder / "live.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            if not report["same_api_source"]:
                raise SystemExit("API source changed during benchmark")
            print(json.dumps({"concurrency": concurrency, **{k: v for k, v in report["batches"][-1].items()
                              if k != "domains"}}), flush=True)


def cli() -> None:
    options = parser(repeat=False)
    options.add_argument("--output", required=True, type=Path)
    options.add_argument("--concurrency", type=int, nargs="+", choices=(1, 2, 4), default=[4])
    options.add_argument("--split", choices=("development", "challenge", "all"), default="development")
    options.add_argument("--timeout", type=float, default=180)
    options.add_argument("--limit", type=int, help="unbalanced smoke only")
    args = options.parse_args()
    if args.timeout <= 0 or (args.limit is not None and args.limit <= 0):
        options.error("timeout and limit must be positive")
    asyncio.run(main(args))


if __name__ == "__main__":
    cli()
