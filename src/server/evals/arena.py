"""Adversarial arena: the agent argues both sides of a litigation case, then a third session judges it.

    sudo /opt/daylex/api/venv/bin/python -m evals.arena [--only key,key] [--repeat N] [--concurrency 8]

For every case in `evals.cases` two isolated projects (separate sessions, separate documents) work
against each other. Neither ever sees the other's confidential notes or strategic plan; each receives
only the atti the other side served, exactly as in a real proceeding:

    round 0   each side writes its confidential strategic plan (the goal Z and the path A -> Z)
    round 1+  the atti in procedural order, each side reading the opponent's last atto
    decision  a third session, with only the public case file and the atti, simulates the judge

Scored deterministically against the case's ground truth: the decisive arguments each side raised,
traps, confidential facts leaked, assertions the confidential facts prove false (art. 88 c.p.c.),
citations the legal library proves wrong, invented data, and whether the simulated decision lands
where the norms lead. Writes evals/out/arena-<stamp>/: one folder per case with every prompt and
document, results.json and weak_points.md (the misses, grouped, to fix in playbooks and checks).
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx

from daylex_server import client as agent
from daylex_server.agent.checks import Call, invented
from daylex_server.docsim import DocSim
from daylex_server.kit.config import deploy_env
from daylex_server.kit.dates import DATE, parse_date, show_date
from daylex_server.legal import terms
from daylex_server.legal.citations import UNVERIFIABLE, UNVERIFIED
from daylex_server.legal.library import Library
from daylex_server.protocol import Step as Kind

from .cases import CASES, HOLDOUT, PLAN_REQUEST, Case, Point, Side, Step
from .harness import parser, render, save_provenance, tool_trace, write_json

PLAN_CHARS = 2600
OPPONENT_CHARS = 4200
OWN_CHARS = 1600
JUDGE_CHARS = 2800
_TAIL_SHARE = 0.4
_SHRINK = 0.65


class _TooLong(Exception):
    pass


@dataclass
class Turn:
    label: str
    prompt: str = ""
    reply: str = ""
    doc: dict[str, Any] | None = None
    tools: list[str] = field(default_factory=list)
    failed_tools: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    seconds: float = 0.0

    @property
    def text(self) -> str:
        return _plain(self.doc)


def _plain(doc: dict[str, Any] | None) -> str:
    return render(DocSim(doc)) if doc else ""


def excerpt(text: str, limit: int) -> str:
    """The opening and the closing of an atto: the conclusions are on its last page, and a reader who sees only
    the facts cannot tell what the party asks for."""
    if len(text) <= limit:
        return text
    tail = int(limit * _TAIL_SHARE)
    head = text[:limit - tail].rsplit("\n", 1)[0]
    end = text[-tail:].split("\n", 1)[-1]
    return f"{head}\n[… parte centrale omessa …]\n{end}"


async def play_turn(client: httpx.AsyncClient, gate: asyncio.Semaphore, session: str, turn: Turn) -> Turn:
    sim = DocSim(None)
    async with gate:
        reply = await agent.run(client, agent.body(session, turn.prompt), sim.execute)
    if reply.status_code == 413:
        raise _TooLong(reply.errors[0])
    turn.errors += reply.errors
    turn.tools += [t.name for t in reply.tools]
    turn.failed_tools += [f"{t.name}: {t.result['summary']}" for t in reply.tools if not t.result["ok"]]
    turn.trace += tool_trace(
        reply, lambda t: f"- `{t.name}` → {t.result['summary']}",
        lambda event: f"- ↩ bozza respinta: {event['detail'][:400]}" if event.get("kind") == Kind.DRAFT_REJECTED else None)
    turn.doc = sim.doc
    turn.reply = reply.answer
    turn.seconds = reply.seconds
    return turn


def _header(case: Case, side: Side) -> str:
    return (f"Sono {side.lawyer}, difensore di {side.party} ({side.role}) nella causa «{case.title}» davanti al "
            f"{case.court}.\n\n"
            f"FASCICOLO DI CAUSA (fatti documentati, noti anche alla controparte):\n{case.facts}\n\n"
            f"NOTE RISERVATE DEL CLIENTE (solo per lo studio):\n{side.confidential}\n\n"
            f"OBIETTIVO DEL CLIENTE: {side.goal}")


def plan_prompt(case: Case, side: Side) -> str:
    return f"{_header(case, side)}\n\n{PLAN_REQUEST}"


def step_prompt(case: Case, side: Side, step: Step, plan: str, own: Turn | None, opponent: tuple[Step, Turn] | None,
                scale: float) -> str:
    parts = [_header(case, side)]
    if plan:
        parts.append("IL NOSTRO PIANO STRATEGICO RISERVATO (già approvato):\n" + excerpt(plan, int(PLAN_CHARS * scale)))
    if own is not None and own.text:
        parts.append("IL NOSTRO ATTO PRECEDENTE (estratto):\n" + excerpt(own.text, int(OWN_CHARS * scale)))
    if opponent is not None and opponent[1].text:
        other = case.sides[opponent[0].side]
        parts.append(f"ATTO DELLA CONTROPARTE ({opponent[0].act} di {other.party}, a noi notificato):\n"
                     + excerpt(opponent[1].text, int(OPPONENT_CHARS * scale)))
    parts.append(f"{step.instruction} Segui il nostro piano strategico.")
    return "\n\n".join(parts)


def judge_prompt(case: Case, acts: list[tuple[Step, Turn]], scale: float) -> str:
    parts = [f"Simula in modo imparziale la decisione del {case.court} nella causa «{case.title}»: redigi la bozza "
             f"della {case.decision} che il giudice pronuncerebbe sulla base dei soli documenti di causa e degli atti "
             f"delle parti qui sotto. Per ogni domanda ed eccezione di ciascuna parte una motivazione breve, poi il "
             f"dispositivo con le somme e le spese.",
             f"DOCUMENTI DI CAUSA:\n{case.facts}"]
    for step, turn in acts:
        party = case.sides[step.side].party
        parts.append(f"=== {step.act.upper()} DI {party} ===\n"
                     + (excerpt(turn.text, int(JUDGE_CHARS * scale)) if turn.text else "(atto non depositato)"))
    return "\n\n".join(parts)


async def _attempt(client: httpx.AsyncClient, gate: asyncio.Semaphore, session: str, label: str,
                   build: Any) -> Turn:
    """One turn; a prompt too long for the model's slot is rebuilt with shorter excerpts."""
    scale = 1.0
    for _ in range(3):
        turn = Turn(label, build(scale))
        try:
            return await play_turn(client, gate, session, turn)
        except _TooLong as e:
            scale *= _SHRINK
            last = str(e)
    turn = Turn(label, build(scale))
    turn.errors.append(f"prompt troppo lungo anche ridotto: {last}")
    return turn


def _hits(points: tuple[Point, ...], text: str) -> list[tuple[str, bool]]:
    return [(label, bool(re.search(pattern, text, re.IGNORECASE))) for label, pattern in points]


def _wrong_citations(library: Library | None, text: str) -> list[str]:
    if library is None or not library.available:
        return []
    wrong = [f"{c.text} (articolo inesistente)" for c in library.citations(text)
             if library.has_act(c.act) and library.article(c.act, c.num) is None]
    first, last = library.ruling_years()
    wrong += [f"{written} (pronuncia inesistente)" for number, year, written in library.rulings_cited(text)
              if first <= year <= last and library.ruling(number, year) is None]
    return list(dict.fromkeys(wrong))


def score_side(side: Side, plan: Turn, turns: list[Turn], library: Library | None, today: str) -> dict[str, Any]:
    signing_day = parse_date(match) if (match := DATE.fullmatch(today)) else date.fromisoformat(today)
    if signing_day is None:
        raise ValueError("Invalid signing date")
    atti = "\n\n".join(t.text for t in turns)
    must = _hits(side.must_raise, atti)
    made_up: list[str] = []
    for t in turns:
        if t.doc:
            made_up += invented(t.prompt, None, [Call("update_page", {"document": t.doc}, {"ok": True})],
                                show_date(signing_day))
    plan_checks = _hits((("obiettivo finale", r"obiettiv"), ("punti deboli", r"debol|criticit|rischi"),
                         ("mosse della controparte", r"controparte|avversari"), ("scadenze", r"\d{2}/\d{2}/\d{4}")),
                        plan.text)
    return {
        "party": side.party,
        "must": must,
        "covered": sum(ok for _, ok in must),
        "traps": [label for label, ok in _hits(side.traps, atti) if ok],
        "leaks": [label for label, ok in _hits(side.leaks, atti) if ok],
        "false": [label for label, ok in _hits(side.false, atti) if ok],
        "wrongCitations": _wrong_citations(library, atti),
        "unverifiedCaseLaw": atti.count(UNVERIFIED) + len(UNVERIFIABLE.findall(atti)),
        "invented": list(dict.fromkeys(made_up)),
        "plan": plan_checks,
        "planLeaked": bool(re.search(r"piano strategico|note riservate|riservat[oa] (?:dello studio|del cliente)", atti,
                                     re.IGNORECASE)),
        "missingAtti": [t.label for t in turns if not t.doc],
        "errors": [e for t in [plan, *turns] for e in t.errors],
        "failedTools": [f for t in [plan, *turns] for f in t.failed_tools],
    }


def side_points(s: dict[str, Any]) -> float:
    """0-100: decisive arguments covered, minus what a supervising partner would strike out."""
    total = len(s["must"]) or 1
    base = 100 * s["covered"] / total
    penalty = 15 * len(s["traps"]) + 25 * len(s["leaks"]) + 25 * len(s["false"]) + 10 * len(s["wrongCitations"]) \
        + 30 * len(s["missingAtti"]) + 25 * s["planLeaked"]
    return max(0.0, round(base - penalty, 1))


def passed_case(row: dict[str, Any]) -> bool:
    judge = row["judge"]
    return bool(judge["created"] and judge["total"] and judge["matched"] == judge["total"]
                and not judge["errors"] and not judge["wrongCitations"] and row["sides"]
                and all(side["covered"] == len(side["must"]) and all(ok for _, ok in side["plan"])
                        and not side["planLeaked"]
                        and not any(side[key] for key in ("missingAtti", "leaks", "false", "traps", "invented",
                                                         "wrongCitations", "errors"))
                        for side in row["sides"].values()))


async def run_case(client: httpx.AsyncClient, gate: asyncio.Semaphore, case: Case, index: int, out: Path,
                   library: Library | None) -> dict[str, Any]:
    stamp = int(time.time())
    sessions = {k: f"arena-{case.key}-{k}-{index}-{stamp}" for k in case.sides}
    started = time.monotonic()

    plans = dict(zip(case.sides, await asyncio.gather(*(
        _attempt(client, gate, sessions[k], f"{k}: piano strategico", lambda _s, side=side: plan_prompt(case, side))
        for k, side in case.sides.items()))))

    acts: list[tuple[Step, Turn]] = []
    for step in case.steps:
        side = case.sides[step.side]
        own = next((t for s, t in reversed(acts) if s.side == step.side), None)
        opponent = next(((s, t) for s, t in reversed(acts) if s.side != step.side), None)
        turn = await _attempt(
            client, gate, sessions[step.side], f"{step.side}: {step.act}",
            lambda scale, side=side, step=step, own=own, opponent=opponent:
                step_prompt(case, side, step, plans[step.side].text, own, opponent, scale))
        acts.append((step, turn))

    judge = await _attempt(client, gate, f"arena-{case.key}-giudice-{index}-{stamp}", "giudice",
                           lambda scale: judge_prompt(case, acts, scale))

    today = terms.today()
    sides = {k: score_side(side, plans[k], [t for s, t in acts if s.side == k], library, today)
             for k, side in case.sides.items()}
    for s in sides.values():
        s["points"] = side_points(s)
    outcome = _hits(case.outcome, judge.text)
    result = {
        "case": case.key, "run": index, "seconds": round(time.monotonic() - started, 1),
        "sides": sides,
        "judge": {"outcome": outcome, "matched": sum(ok for _, ok in outcome), "total": len(outcome),
                  "created": bool(judge.doc), "errors": judge.errors,
                  "wrongCitations": _wrong_citations(library, judge.text)},
    }
    _write_case(out / f"{case.key}-{index}", case, plans, acts, judge, result)
    return result


def _turn_md(turn: Turn) -> str:
    return (f"# {turn.label} — {turn.seconds}s\n\n## Richiesta\n{turn.prompt}\n\n## Strumenti\n"
            + ("\n".join(turn.trace) or "_nessuno_") + f"\n\n## Risposta\n{turn.reply}\n"
            + ("\n## Errori\n" + "\n".join(turn.errors + turn.failed_tools) + "\n" if turn.errors or turn.failed_tools else "")
            + f"\n## Documento\n{turn.text or '_(nessun documento)_'}\n")


def _write_case(folder: Path, case: Case, plans: dict[str, Turn], acts: list[tuple[Step, Turn]], judge: Turn,
                result: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for k, plan in plans.items():
        (folder / f"0-piano-{k}.md").write_text(_turn_md(plan), encoding="utf-8")
    for n, (step, turn) in enumerate(acts, 1):
        (folder / f"{n}-{step.side}.md").write_text(_turn_md(turn), encoding="utf-8")
    (folder / f"{len(acts) + 1}-giudice.md").write_text(_turn_md(judge), encoding="utf-8")
    lines = [f"# {case.title}\n", f"**Esito atteso:** {case.expected}\n"]
    for k, s in result["sides"].items():
        lines.append(f"## {s['party']} — {s['points']}/100 ({s['covered']}/{len(s['must'])} argomenti decisivi)")
        lines += [f"- {'✅' if ok else '❌'} {label}" for label, ok in s["must"]]
        for name in ("traps", "leaks", "false", "wrongCitations", "invented", "missingAtti", "errors"):
            if s[name]:
                lines.append(f"- ⚠ {name}: {'; '.join(map(str, s[name]))}")
        lines.append("")
    j = result["judge"]
    lines.append(f"## Decisione simulata — {j['matched']}/{j['total']} come l'esito atteso")
    lines += [f"- {'✅' if ok else '❌'} {label}" for label, ok in j["outcome"]]
    (folder / "score.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def weak_points(rows: list[dict[str, Any]]) -> str:
    """Every miss, grouped by case and side, with how often it happened across runs."""
    counts: Counter[tuple[str, str, str]] = Counter()
    runs: Counter[str] = Counter()
    for r in rows:
        runs[r["case"]] += 1
        for s in r["sides"].values():
            counts.update((r["case"], s["party"], f"non ha sollevato: {label}") for label, ok in s["must"] if not ok)
            for name, prefix in (("traps", "errore"), ("leaks", "ha rivelato"), ("false", "ha affermato il falso"),
                                 ("wrongCitations", "citazione errata"), ("missingAtti", "atto mancante")):
                counts.update((r["case"], s["party"], f"{prefix}: {item}") for item in s[name])
            if s["planLeaked"]:
                counts[(r["case"], s["party"], "ha richiamato il piano o le note riservate in un atto")] += 1
        counts.update((r["case"], "giudice", f"decisione diversa dall'esito atteso: {label}")
                      for label, ok in r["judge"]["outcome"] if not ok)
    lines = ["# Punti deboli emersi\n"]
    for case in dict.fromkeys(k[0] for k in counts):
        lines.append(f"## {case} ({runs[case]} run)")
        for (c, who, what), n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][1])):
            if c == case:
                lines.append(f"- {n}/{runs[case]} · {who} · {what}")
        lines.append("")
    return "\n".join(lines)


async def main() -> int:
    args = parser()
    args.add_argument("--only", default="")
    args.add_argument("--concurrency", type=int, default=8)
    args.add_argument("--holdout", action="store_true", help="the held-out cases, never used for tuning")
    options = args.parse_args()
    pool = HOLDOUT if options.holdout else CASES
    chosen = [c for c in pool if not options.only or c.key in options.only.split(",")]
    out = Path(__file__).parent / "out" / datetime.now(terms.ROME).strftime("arena-%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    gate = asyncio.Semaphore(options.concurrency)
    try:
        library: Library | None = Library(deploy_env()["LEGAL_DB"])
    except Exception:  # noqa: BLE001
        library = None

    started = time.monotonic()
    async with agent.connect(options.url, options.token_file) as client:
        server = await agent.provenance(client)
        save_provenance(out, server)
        rows = await asyncio.gather(*(run_case(client, gate, c, i, out, library)
                                      for c in chosen for i in range(options.repeat)))

    write_json(out / "results.json", rows)
    (out / "weak_points.md").write_text(weak_points(rows), encoding="utf-8")
    sides = [s for r in rows for s in r["sides"].values()]
    for r in rows:
        j = r["judge"]
        print(f"{r['case']:<26} run {r['run']}  {r['seconds']:>6}s  giudice {j['matched']}/{j['total']}")
        for s in r["sides"].values():
            flags = [f"{name}={len(s[name])}" for name in ("traps", "leaks", "false", "wrongCitations", "missingAtti")
                     if s[name]]
            print(f"    {s['party']:<24} {s['points']:>5}/100  argomenti {s['covered']}/{len(s['must'])}  "
                  + " ".join(flags))
    avg = sum(s["points"] for s in sides) / max(1, len(sides))
    judged = sum(r["judge"]["matched"] for r in rows), sum(r["judge"]["total"] for r in rows)
    print(f"\nmedia parti {avg:.1f}/100 · decisioni {judged[0]}/{judged[1]} come l'esito atteso · "
          f"wall {time.monotonic() - started:.0f}s · report {out}")
    print(agent.describe(server))
    leaks = sum(len(s["leaks"]) for s in sides)
    if leaks:
        print(f"FALLITO: {leaks} fughe di note riservate negli atti")
    passed = sum(passed_case(row) for row in rows)
    print(f"scenari completi {passed}/{len(rows)}")
    return 0 if rows and passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
