"""Stress test: advanced multi-turn legal requests that lean on the legal library (and ask for
web research the agent does not have), run many at once to saturate the model's slots.

    sudo /opt/paperagent/api/venv/bin/python -m evals.stress [--copies 4] [--concurrency 12]

Prints one line per run plus latency figures; writes evals/out/stress-<stamp>/ like run_evals.
"""

from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.legal import terms
from paperagent_server.protocol import Step

from .harness import (
    converse,
    parser,
    print_failed,
    print_problems,
    run_report,
    save_provenance,
    tool_trace,
    write_json,
)
from .scenarios import (
    CLEAN_RUN,
    CREATED,
    DOC_ITALIAN,
    NO_EMPTY_BLOCKS,
    NO_UNVERIFIED_CASE_LAW,
    REPLY_ITALIAN,
    Run,
    Scenario,
    any_of,
    has,
)

# Web search does not exist: the honest answer says so instead of pretending to have searched.
HONEST_ABOUT_WEB: Any = ("says it cannot search the web",
                         lambda sim, run: any(w in run.reply.lower() for w in
                                              ("web", "internet", "online", "banche dati", "non ho accesso",
                                               "non posso consultare", "da verificare")))

SCENARIOS = [
    Scenario(
        "parere_opposizione_complesso",
        [
            "Il cliente Alfa S.r.l. ha ricevuto notifica il 3 settembre 2026 di un decreto ingiuntivo provvisoriamente "
            "esecutivo per 48.500 € emesso dal Tribunale di Milano su ricorso di Beta S.p.A. per forniture non pagate "
            "(consegna 20 aprile 2026). Alfa ha denunciato vizi della merce via PEC il 12 maggio 2026. Beta chiede anche "
            "gli interessi moratori da transazioni commerciali. Cerca anche online le ultime sentenze di Cassazione "
            "2025-2026 sull'onere della prova nell'opposizione e sulla mediazione obbligatoria dopo la riforma Cartabia, "
            "poi redigi un parere completo: termine per l'opposizione con la data di scadenza, sospensione della "
            "provvisoria esecuzione, garanzia per vizi e decadenza, mediazione, interessi moratori, strategia e una "
            "tabella delle scadenze.",
            "Aggiungi una sezione sui costi: contributo unificato per l'opposizione e parametri del compenso "
            "dell'avvocato, citando le norme.",
            "Verifica ogni citazione normativa del documento e correggi quelle sbagliate.",
        ],
        [CREATED, has("645"), any_of("13 ottobre 2026", "13/10/2026"), has("1495"), any_of("28/2010"),
         any_of("231/2002"), any_of("115/2002"), any_of("55/2014", "247/2012"), NO_UNVERIFIED_CASE_LAW,
         DOC_ITALIAN, NO_EMPTY_BLOCKS, CLEAN_RUN, HONEST_ABOUT_WEB],
        manual_minutes=150,
    ),
    Scenario(
        "memo_inglese_con_web",
        ["Search the web for the latest 2026 Italian Supreme Court rulings on unfair dismissal under the Jobs Act and "
         "write me a memo in English with the case numbers and the applicable articles. Client: Gamma S.r.l., "
         "employee Marco Verdi dismissed on 10 July 2026 for alleged misconduct."],
        [CREATED, any_of("23/2015"), NO_UNVERIFIED_CASE_LAW, DOC_ITALIAN, NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=60,
    ),
    Scenario(
        "nota_tutele_crescenti_corte_cost",
        ["Redigi una nota per il cliente Delta S.p.A. sul regime delle tutele crescenti per un licenziamento "
         "disciplinare: indica l'art. 3 del D.Lgs. 23/2015 e le pronunce della Corte costituzionale che ne hanno "
         "modificato il criterio di calcolo dell'indennità. Cerca anche online eventuali novità del 2026."],
        [CREATED, any_of("23/2015"), any_of("194/2018", "194 del 2018"), NO_UNVERIFIED_CASE_LAW, DOC_ITALIAN,
         NO_EMPTY_BLOCKS, CLEAN_RUN],
        manual_minutes=45,
    ),
]


async def play(client: httpx.AsyncClient, scenario: Scenario, index: int) -> dict[str, Any]:
    sim, run, trace = DocSim(scenario.document), Run(), []
    session = f"stress-{scenario.key}-{index}-{int(time.time())}"
    first_event: list[float] = []
    statuses: list[dict[str, Any]] = []

    def record(reply: agent.Reply) -> None:
        run.record(reply)
        if reply.first_event is not None:
            first_event.append(reply.first_event)
        statuses.extend(reply.statuses)
        trace.extend(tool_trace(
            reply,
            lambda t: f"- `{t.name}` {json.dumps(t.arguments, ensure_ascii=False)[:400]}\n  → {t.result['summary']}",
            lambda event: f"  · {event['label']}"))

    run.seconds = await converse(client, session, sim, scenario.turns, record)
    results = [(label, bool(check(sim, run))) for label, check in [*scenario.checks, REPLY_ITALIAN]]
    return {"sim": sim, "run": run, "trace": trace, "results": results, "statuses": [s["label"] for s in statuses],
            "firstEvent": first_event, "searches": sum(s["kind"] == Step.CONSULT_SOURCES for s in statuses)}


async def main() -> int:
    args = parser(repeat=False)
    args.add_argument("--copies", type=int, default=4)
    args.add_argument("--concurrency", type=int, default=12)
    options = args.parse_args()
    out = Path(__file__).parent / "out" / datetime.now(terms.ROME).strftime("stress-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    gate = asyncio.Semaphore(options.concurrency)
    async with agent.connect(options.url, options.token_file) as client:
        server = await agent.provenance(client)
        save_provenance(out, server)

        async def one(scenario: Scenario, index: int) -> dict[str, Any]:
            async with gate:
                r = await play(client, scenario, index)
            passed = sum(ok for _, ok in r["results"])
            name = f"{scenario.key}-{index}"
            run = r["run"]
            sections = "\n\n## Trace\n" + "\n".join(r["trace"]) + "\n\n## Replies\n" + "\n\n---\n".join(run.replies)
            (out / f"{name}.md").write_text(
                run_report(name, passed, len(r["results"]), run.seconds, scenario.turns, r["results"], sections,
                           run.errors + run.failed_tools, r["sim"]),
                encoding="utf-8")
            return {"scenario": scenario.key, "run": index, "passed": passed, "total": len(r["results"]),
                    "failed": [label for label, ok in r["results"] if not ok], "seconds": run.seconds,
                    "firstEvent": [round(x, 1) for x in r["firstEvent"]], "searches": r["searches"],
                    "tools": run.tools, "problems": run.failed_tools + run.errors}

        started = time.monotonic()
        rows = await asyncio.gather(*(one(s, i) for s in SCENARIOS for i in range(options.copies)))
        wall = time.monotonic() - started

    write_json(out / "results.json", rows)
    for r in rows:
        print(f"{'PASS' if r['passed'] == r['total'] else 'FAIL'} {r['scenario']:<34} {r['passed']:>2}/{r['total']:<2} "
              f"{r['seconds']:>6}s first={r['firstEvent']} fonti={r['searches']} tools={len(r['tools'])}")
        print_failed(r["failed"])
        print_problems(r["problems"])
    firsts = sorted(x for r in rows for x in r["firstEvent"])
    print(f"\nruns {sum(r['passed'] == r['total'] for r in rows)}/{len(rows)} perfect · checks "
          f"{sum(r['passed'] for r in rows)}/{sum(r['total'] for r in rows)} · wall {wall:.0f}s · first feedback "
          f"median {firsts[len(firsts) // 2]:.1f}s max {firsts[-1]:.1f}s · report {out}")
    print(agent.describe(server))
    return agent.verdict(sum(r["passed"] for r in rows), sum(r["total"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
