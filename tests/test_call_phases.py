"""Every call to the model is named by its Phase, and the run log adds, per call and per phase, only numbers."""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import json
from pathlib import Path

from test_runs import DOC, ScriptedModel, _para, _run, _settings

from paperagent_server.agent.hooks import REPAIR_PHASES
from paperagent_server.agent.runs import RunManager
from paperagent_server.agent.runstate import Phase, RunMetrics, RunState, phase_totals
from paperagent_server.agent.scope import IntentGate
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.llm import Completion, Timings
from paperagent_server.legal.library import Library

PACKAGE = Path(__file__).resolve().parents[1] / "paperagent_server"
# The scheduler's entry points, and the pipeline's one helper over them: every generation goes through one.
ENTRY_POINTS = {"generate", "structured", "gather", "_json"}


def _calls(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _receiver(call: ast.Call) -> str:
    return ast.unparse(call.func.value) if isinstance(call.func, ast.Attribute) else ""


def test_no_call_to_the_model_without_its_phase() -> None:
    missing, found = [], 0
    for path in sorted(PACKAGE.rglob("*.py")):
        for call in _calls(ast.parse(path.read_text("utf-8"))):
            name = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
            if name == "first_structured" or (name in ENTRY_POINTS and _receiver(call) != "asyncio"):
                found += 1
                if not any(k.arg == "phase" for k in call.keywords):
                    missing.append(f"{path.name}:{call.lineno} {name}")
    assert found >= 15 and not missing, missing


def test_only_the_scheduler_asks_the_model_server_to_generate() -> None:
    # A stream opened anywhere else would spend tokens the run log never sees.
    callers = sorted({path.name for path in PACKAGE.rglob("*.py")
                      for call in _calls(ast.parse(path.read_text("utf-8")))
                      if isinstance(call.func, ast.Attribute) and call.func.attr == "stream"
                      and "llm" in _receiver(call)})
    assert callers == ["scheduler.py"]


def test_the_log_names_each_call_by_its_phase_with_numbers_only(tmp_path: Path) -> None:
    create = ("tools", [("create_document", {"title": "Diffida Rossi contro Edilnord", "pages": [
        {"title": "Diffida a Edilnord S.r.l.", "blocks": [_para("Spett.le Edilnord, paghi 18.450,00 €.")]}]})])
    _, log, _ = _run(tmp_path, "Scrivi una diffida a Edilnord per 18.450,00 €.",
                     [create, ("text", "Ho scritto la diffida.")])
    assert [c["phase"] for c in log["calls"]][:2] == [Phase.STEP, Phase.REPLY]
    first = log["calls"][0]
    assert (first["promptN"], first["genN"], first["capped"]) == (10, 5, False) and first["wallMs"] >= 0
    assert log["phaseTotals"][Phase.STEP]["calls"] == 1 and log["phaseTotals"][Phase.STEP]["genN"] == 5
    assert sum(row["calls"] for row in log["phaseTotals"].values()) == len(log["calls"])
    line = json.dumps(log["calls"]) + json.dumps(log["phaseTotals"])
    assert "Edilnord" not in line and "18.450" not in line
    for call in log["calls"]:
        assert set(call) <= {"phase", "promptN", "cachedN", "genN", "promptMs", "genMs", "wallMs", "capped",
                             "failed"}


def test_a_reply_sent_back_makes_the_next_step_a_repair(tmp_path: Path) -> None:
    english = ("text", "The deposit is kept by the party who receives it and the court will decide about it.")
    _, log, _ = _run(tmp_path, "Spiegami la caparra confirmatoria.", [english, ("text", "La caparra resta.")])
    assert [c["phase"] for c in log["calls"]][:2] == [Phase.REPLY, Phase.REPAIR]
    assert REPAIR_PHASES["reply_provenance"] is Phase.PROVENANCE_REPAIR


def test_a_call_cut_at_the_output_limit_is_capped_and_the_pages_after_it_are_named(tmp_path: Path) -> None:
    cut = ("cut", "create_document", '{"title": "Parere", "pages": [{"title": "Premessa", "blocks": [{"type": "par')
    create = ("tools", [("create_document", {"title": "Parere", "pages": [
        {"title": "Premessa", "blocks": [_para("Il parere riguarda la caparra.")]}]})])
    _, log, _ = _run(tmp_path, "Scrivi un parere sulla caparra confermatoria.", [cut, create])
    phases = [c["phase"] for c in log["calls"]]
    assert log["calls"][0]["capped"] is True and phases[1] == Phase.PAGE
    assert log["phaseTotals"][Phase.STEP]["capped"] == 1


def test_a_call_the_server_refuses_counts_its_time_as_failed(tmp_path: Path) -> None:
    error = ("error", "model server returned 500: tool call arguments: unexpected end of input")
    _, log, _ = _run(tmp_path, "Aggiorna la diffida.", [error, ("text", "Fatto.")], DOC)
    failed = log["calls"][0]
    assert failed["phase"] == Phase.STEP and failed["failed"] is True and failed["capped"] is True
    assert "promptN" not in failed and log["phaseTotals"][Phase.STEP]["failed"] == 1


def test_the_intake_filter_call_is_in_the_runs_line(tmp_path: Path) -> None:
    class Filter:
        async def structured(self, *args, phase, **kwargs):  # type: ignore[no-untyped-def]
            args[3].account(Completion(prompt_tokens=900, completion_tokens=30,
                                       timings=Timings(800, 120.0, 900.0)), phase)
            yield {"type": "json", "data": {"purpose": "legal", "capability": "available"}}

    settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
    manager = RunManager(settings, ScriptedModel([("text", "La caparra resta.")]), Library(""),  # type: ignore[arg-type]
                         Store(str(tmp_path / "files")))
    manager.intent = IntentGate(Filter(), "catalogo")
    from test_voice import speaking
    speaking(manager)

    async def go() -> None:
        plan = await manager.prepare({"sessionId": "s", "prompt": "Spiegami la caparra.", "history": []})
        async for _ in manager.execute(plan):
            pass

    asyncio.run(go())
    log = json.loads((tmp_path / "runs.jsonl").read_text("utf-8").splitlines()[-1])
    assert log["calls"][0] == {"phase": Phase.INTAKE, "promptN": 900, "genN": 30, "capped": False, "cachedN": 800,
                               "promptMs": 120, "genMs": 900}
    assert log["phaseTotals"][Phase.INTAKE]["cachedN"] == 800 and log["calls"][1]["phase"] == Phase.REPLY


def test_phase_totals_sum_each_number_per_phase() -> None:
    metrics = RunMetrics()
    metrics.account(Completion(prompt_tokens=100, completion_tokens=400, finish_reason="length",
                               timings=Timings(60, 50.4, 14000.6)), Phase.NORMS, 15000.2)
    metrics.account(Completion(prompt_tokens=50, completion_tokens=10, tool_calls=[]), Phase.STEP, 400.0)
    metrics.failed(Phase.NORMS, 2000.0)
    assert phase_totals(metrics.calls) == {
        Phase.NORMS: {"calls": 2, "capped": 1, "failed": 1, "promptN": 100, "cachedN": 60, "genN": 400,
                      "promptMs": 50, "genMs": 14001, "wallMs": 17000},
        Phase.REPLY: {"calls": 1, "promptN": 50, "genN": 10, "wallMs": 400}}
    assert metrics.entry(RunState(messages=[]))["phaseTotals"] == phase_totals(metrics.calls)


def test_the_phase_report_reads_only_the_lawyers_runs(tmp_path: Path) -> None:
    from scripts.phase_report import report, rows
    lawyer = {"ts": "2026-11-16T09:00:00+00:00", "session": "u_1", "outcome": "done", "calls": [
        {"phase": "norms", "promptN": 900, "genN": 300, "promptMs": 1000, "genMs": 9000, "wallMs": 10100},
        {"phase": "reply", "promptN": 5000, "genN": 100, "promptMs": 3000, "genMs": 3000, "wallMs": 6100}]}
    bench = {**lawyer, "session": "s_bench"}
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in (lawyer, bench, {"ts": "x"})) + "\nnot json\n", "utf-8")
    found = rows(path, "", False)
    assert found == [lawyer]
    table = report(found)
    norms = next(line for line in table.splitlines() if line.startswith("norms"))
    assert norms.split()[-3:] == ["75.0", "25.0", "75.0"]  # its share of the tokens written, of reading, of writing
    assert "outcomes done 1" in table
