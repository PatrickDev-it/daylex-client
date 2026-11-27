"""Runs the law-firm scenarios against the live agent API and scores them.

    sudo /opt/daylex/api/venv/bin/python -m evals.run_evals [--only key,key] [--repeat N]

Writes evals/out/<stamp>/results.json and one <scenario>.md per run (the final document
as a reader would see it, plus the tool calls), for review.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from daylex_server import client as agent
from daylex_server.agent.capacity import RUNS_PER_HOLDER
from daylex_server.agent.checks import Call, invented
from daylex_server.docsim import DocSim
from daylex_server.legal import terms

from .harness import (
    converse,
    parser,
    print_failed,
    print_problems,
    run_report,
    save_provenance,
    write_json,
)
from .scenarios import REPLY_ITALIAN, SCENARIOS, Run, Scenario


async def play(client: httpx.AsyncClient, scenario: Scenario, index: int) -> tuple[DocSim, Run, list[str]]:
    sim = DocSim(scenario.document)
    run = Run()
    trace: list[str] = []

    def record(reply: agent.Reply) -> None:
        run.record(reply)
        trace.extend(f"- `{t.name}` {json.dumps(t.arguments, ensure_ascii=False)[:600]}\n  → {t.result['summary']}"
                     for t in reply.tools)

    session = f"eval-{scenario.key}-{index}-{int(time.time())}"
    run.seconds = await converse(client, session, sim, scenario.turns, record)
    return sim, run, trace


def arguments(argv: list[str] | None = None) -> argparse.Namespace:
    args = parser()
    args.add_argument("--only", default="")
    # One token is one holder: a scenario past what the server admits waits for a slot the others keep retaking.
    args.add_argument("--concurrency", type=int, default=RUNS_PER_HOLDER)
    return args.parse_args(argv)


async def main() -> int:
    options = arguments()
    chosen = [s for s in SCENARIOS if not options.only or s.key in options.only.split(",")]
    out = Path(__file__).parent / "out" / datetime.now(terms.ROME).strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    gate = asyncio.Semaphore(options.concurrency)

    async with agent.connect(options.url, options.token_file) as client:
        server = await agent.provenance(client)
        save_provenance(out, server)

        async def one(scenario: Scenario, index: int) -> dict[str, Any]:
            async with gate:
                sim, run, trace = await play(client, scenario, index)
            results = [(label, bool(check(sim, run))) for label, check in [*scenario.checks, REPLY_ITALIAN]]
            final = [Call("update_page", {"document": sim.doc}, {"ok": True})] if sim.doc else []
            made_up = invented(" ".join(scenario.turns), scenario.document, final, terms.today())
            results.append((f"nothing invented{': ' + ', '.join(made_up) if made_up else ''}", not made_up))
            passed = sum(ok for _, ok in results)
            name = f"{scenario.key}-{index}"
            sections = "\n\n## Tool calls\n" + ("\n".join(trace) or "_none_") + "\n\n## Reply\n" + run.reply
            (out / f"{name}.md").write_text(
                run_report(name, passed, len(results), run.seconds, scenario.turns, results, sections,
                           run.errors + run.failed_tools, sim),
                encoding="utf-8")
            return {"scenario": scenario.key, "run": index, "passed": passed, "total": len(results),
                    "failed": [label for label, ok in results if not ok], "seconds": run.seconds,
                    "manualMinutes": scenario.manual_minutes, "tools": run.tools,
                    "failedTools": run.failed_tools, "errors": run.errors}

        started = time.monotonic()
        rows = await asyncio.gather(*(one(s, i) for s in chosen for i in range(options.repeat)))

    write_json(out / "results.json", rows)
    checks = sum(r["total"] for r in rows)
    passed = sum(r["passed"] for r in rows)
    perfect = sum(r["passed"] == r["total"] for r in rows)
    for r in rows:
        mark = "PASS" if r["passed"] == r["total"] else "FAIL"
        print(f"{mark} {r['scenario']:<28} {r['passed']:>2}/{r['total']:<2} {r['seconds']:>6}s  tools={r['tools']}")
        print_failed(r["failed"])
        print_problems(r["failedTools"] + r["errors"])
    agent_minutes = sum(r["seconds"] for r in rows) / 60
    manual = sum(r["manualMinutes"] for r in rows)
    print(f"\nscenarios {perfect}/{len(rows)} perfect · checks {passed}/{checks} · wall {time.monotonic() - started:.0f}s "
          f"· agent {agent_minutes:.1f} min vs ~{manual} min by hand · report {out}")
    print(agent.describe(server))
    return agent.verdict(passed, checks)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
