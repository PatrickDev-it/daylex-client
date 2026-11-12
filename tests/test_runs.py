"""The run, end to end on a scripted model: how it ends, what it tells the model, and what its log keeps."""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import json
import sqlite3
from contextlib import aclosing
from pathlib import Path
from typing import Any

import pytest

from paperagent_server import runs, scheduler
from paperagent_server.admission import MIN_STEP_TOKENS, Admission, PreflightError
from paperagent_server.analysis import DIGEST_HEAD, explained_in
from paperagent_server.config import Settings
from paperagent_server.context import LAST_REPLY_CHARS, SUMMARY_KEPT, SYSTEM_PROMPT, summary_only, trim_history
from paperagent_server.docsim import DocSim
from paperagent_server.fascicolo import Store
from paperagent_server.gates import CALL_GATES, IDLE, GateCall, Kind, Parsed, Refusal, first_refusal
from paperagent_server.hooks import POST_REPLY_HOOKS
from paperagent_server.legal import build
from paperagent_server.legal.library import Library
from paperagent_server.llm import Completion, LlmError, ToolArgs, ToolCall, ToolStart
from paperagent_server.runs import RunManager
from paperagent_server.runstate import CONSULT_MIN, Plan, RunState
from paperagent_server.scheduler import Scheduler
from paperagent_server.tools import SERVER_TOOLS

PACKAGE = Path(__file__).resolve().parents[1] / "paperagent_server"


class ScriptedModel:
    """Answers each step from a script: ("text", reply), ("tools", [(name, args), ...]) or ("error", message)."""

    def __init__(self, script: list[tuple[Any, ...]]) -> None:
        self.language_bias: dict[str, Any] = {}
        self.script = list(script)
        self.requests: list[list[dict[str, Any]]] = []
        self.tools: list[set[str]] = []  # the tools offered at each step
        self.choices: list[str | None] = []  # the tool_choice of each step

    async def healthy(self) -> bool:
        return True

    async def count_tokens(self, texts: list[str]) -> int:
        return sum(len(t) for t in texts) // 3

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None):  # type: ignore[no-untyped-def]
        self.requests.append(json.loads(json.dumps(messages)))
        self.tools.append({t["function"]["name"] for t in tools})
        self.choices.append(tool_choice)
        step = self.script.pop(0) if self.script else ("text", "Ho completato quanto richiesto.")
        if step[0] == "error":
            raise LlmError(step[1])
        if step[0] == "text":
            yield step[1]
            yield Completion(text=step[1], finish_reason="stop", prompt_tokens=10, completion_tokens=5)
            return
        if step[0] == "cut":  # a call cut at the output limit: arguments that do not parse
            yield ToolStart(step[1])
            calls = [ToolCall(f"c{len(self.requests)}_0", step[1], step[2])]
            yield Completion(tool_calls=calls, finish_reason="length", prompt_tokens=10, completion_tokens=4096)
            return
        calls = []
        preamble = step[2] if len(step) > 2 else ""
        if preamble:
            yield preamble
        for i, (name, args) in enumerate(step[1]):
            raw = json.dumps(args, ensure_ascii=False)
            yield ToolStart(name)
            yield ToolArgs(name, raw)
            calls.append(ToolCall(f"c{len(self.requests)}_{i}", name, raw))
        yield Completion(text=preamble, tool_calls=calls, finish_reason="tool_calls", prompt_tokens=10, completion_tokens=5)


def _para(text: str) -> dict[str, str]:
    return {"type": "paragraph", "text": text}


DOC = {"metadata": {"title": "Diffida Rossi contro Edilnord"}, "pages": [{"title": "Diffida", "blocks": [
    _para("Spett.le Edilnord S.r.l., con la presente vi diffidiamo."),
    _para("Il credito ammonta a 18.450,00 € come da fattura n. 12/2026."),
    _para("In difetto si procederà per vie legali.")]}]}


def _settings(tmp_path: Path, legal_db: Path | None = None, parallel: int = 2, max_steps: int = 12) -> Settings:
    return Settings(llm_url="http://unused", api_token="x" * 40, max_output_tokens=4096, max_steps=max_steps,
                    document_budget_chars=24000, tool_result_budget_chars=16000, history_budget_chars=8000,
                    max_body_bytes=10**8, run_log=str(tmp_path / "runs.jsonl"),
                    legal_db=str(legal_db or tmp_path / "none.sqlite"), lang_bias="", fascicoli_dir=str(tmp_path / "f"),
                    fascicolo_ttl_days=30, access_keys=str(tmp_path / "keys.tsv"), model="test", parallel=parallel,
                    ctx_per_slot=16384)


def _run(tmp_path: Path, prompt: str, script: list[tuple[Any, ...]], document: dict[str, Any] | None = None,
         legal_db: Path | None = None, capability: Any = None, model_type: type[ScriptedModel] | None = None,
         **settings: Any) -> tuple[list[dict[str, Any]], dict[str, Any], ScriptedModel]:
    """One run of `prompt` against a scripted model; `settings` override the test settings by field name."""
    settings = dataclasses.replace(_settings(tmp_path, legal_db), **settings)
    model = (model_type or ScriptedModel)(script)
    manager = RunManager(settings, model, Library(settings.legal_db), Store(settings.fascicoli_dir),  # type: ignore[arg-type]
                         today=lambda: "06/10/2026")
    manager.capability = capability
    from test_voice import speaking  # the voice writes back which moment spoke (rfc/039)
    speaking(manager)
    app = DocSim(document)

    async def go() -> list[dict[str, Any]]:
        plan = await manager.prepare({"sessionId": "s1", "prompt": prompt, "document": document, "history": [],
                                      "attachments": []})
        events = []
        async with aclosing(manager.execute(plan)) as stream:
            async for event in stream:
                events.append(event)
                if event["type"] == "tool_call":
                    manager.submit_tool_result("s1", event["id"], app.execute(event["name"], event["arguments"]))
        return events

    events = asyncio.run(go())
    log = json.loads((tmp_path / "runs.jsonl").read_text("utf-8").splitlines()[-1])
    return events, log, model


def test_steps_that_only_resend_the_document_end_the_run_as_done(tmp_path: Path) -> None:
    same = ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("In difetto agiremo.")})])
    events, log, _ = _run(tmp_path, "Correggi l'ultima riga della diffida.", [same, same, same], DOC)
    assert log["outcome"] == "done_idle"
    assert log["refused"] == {Kind.UNCHANGED: 2} and log["idle"] == 2
    assert events[-1]["type"] == "done"


def test_a_call_that_keeps_failing_stops_the_run(tmp_path: Path) -> None:
    wrong = ("tools", [("update_block", {"page": 1, "block": 9, "content": _para("Testo nuovo.")})])
    _, log, _ = _run(tmp_path, "Aggiorna il blocco 9 della diffida.", [wrong] * 5, DOC)
    assert log["outcome"] == "stuck" and log["refused"] == {Kind.REPEAT: 3}


def test_a_call_a_gate_keeps_refusing_stops_the_run(tmp_path: Path) -> None:
    # Measured (rfc/001): with the consulting tools hidden, 2 of 10 long runs sent the same refused insert_block
    # until the step limit; REPEAT counts only the calls the app ran.
    same = ("tools", [("insert_block", {"page": 1, "position": 1, "block": _para("Premesso che...")})])
    _, log, model = _run(tmp_path, "Scrivi la diffida.", [same] * 8)
    assert log["outcome"] == "stuck" and log["refused"] == {Kind.NO_DOCUMENT: 4}
    assert len(model.tools) == 4  # the refusal, then three identical answers to it


def test_a_refused_call_that_changes_is_not_a_loop(tmp_path: Path) -> None:
    steps = [("tools", [("insert_block", {"page": 1, "position": 1, "block": _para(f"Punto {n}.")})])
             for n in range(4)]
    _, log, _ = _run(tmp_path, "Scrivi la diffida.", steps + [("text", "Non riesco.")])
    assert log["outcome"] != "stuck" and log["refused"] == {Kind.NO_DOCUMENT: 4}


def test_each_call_reaches_the_model_with_its_own_corrected_arguments(tmp_path: Path) -> None:
    # Three edits in one message: the update is shifted by the insert before it. The model must read back the
    # update with its own (corrected) arguments, not the arguments of another call of the message.
    edits = ("tools", [("insert_block", {"page": 1, "position": 2, "block": _para("Interessi moratori dovuti.")}),
                       ("update_block", {"page": 1, "block": 3, "content": _para("Credito di 18.450,00 €.")}),
                       ("remove_block", {"page": 1, "block": 3})])
    _, _, model = _run(tmp_path, "Aggiungi gli interessi e togli l'ultima riga.", [edits], DOC)
    sent = next(m for m in model.requests[-1] if m["role"] == "assistant")["tool_calls"]
    update = json.loads(sent[1]["function"]["arguments"])
    assert update["block"] == 4 and update["content"]["text"] == "Credito di 18.450,00 €."


def test_a_second_pass_sends_a_reply_back_once(tmp_path: Path) -> None:
    english = ("text", "The deposit is kept by the party who receives it and the court will decide about it.")
    events, log, _ = _run(tmp_path, "Spiegami la caparra confirmatoria.", [english, english])
    assert log["followUps"] == ["relanguage"]
    assert sum(e.get("kind") == "relanguage" for e in events) == 1


def test_the_log_names_which_part_of_the_reply_check_sent_it_back(tmp_path: Path) -> None:
    claimed = ("text", "Il documento è stato corretto: sono state rimosse le ripetizioni e gli errori giuridici.")
    events, log, _ = _run(tmp_path, "Correggi il documento.", [claimed, ("text", "Non ho modificato il documento.")], DOC)
    assert log["followUps"] == ["claims"] and log["claims"] == ["no_edit"]
    visible = "".join(e["text"] for e in events if e["type"] == "text")
    assert claimed[1] not in visible
    assert "Non ho modificato il documento." in visible


def test_tool_narration_stays_in_model_context_not_in_the_public_answer(tmp_path: Path) -> None:
    preamble = "Adesso apro il documento e controllo i miei passaggi interni."
    events, _, model = _run(tmp_path, "Qual è il credito?", [
        ("tools", [("read_document", {})], preamble),
        ("text", "Il credito è di 18.450,00 €.")], DOC)
    visible = "".join(e["text"] for e in events if e["type"] == "text")
    assert preamble not in visible
    assert "Il credito è di 18.450,00 €." in visible
    assert any(m.get("content") == preamble for m in model.requests[-1] if m["role"] == "assistant")
    assert any(e["type"] == "status" for e in events)


def test_generation_failure_has_an_actionable_message_without_internal_details(tmp_path: Path) -> None:
    events, log, _ = _run(tmp_path, "Verifica il credito.", [("error", "llama token backend private detail")], DOC)
    error = next(e["message"] for e in events if e["type"] == "error")
    assert error == "[model_error] modifiche già applicate e conservate nel documento: nessuna"  # the voice says it, without the internals
    assert log["outcome"] == "model_error"


def test_failure_after_a_successful_write_keeps_the_document_and_says_so(tmp_path: Path) -> None:
    create = ("tools", [("create_document", {"title": "Nota", "pages": [
        {"title": "Credito", "blocks": [_para("Il credito è di 18.450 €.")]}]})])
    events, log, _ = _run(tmp_path, "Prepara una nota sul credito di 18.450 €.", [create, ("error", "private backend")])
    assert log["tools"].get("create_document") == 1
    error = next(e["message"] for e in events if e["type"] == "error")
    assert error == "[model_error] modifiche già applicate e conservate nel documento: 1" and "private backend" not in error


def test_the_log_keeps_numbers_and_names_never_what_was_written(tmp_path: Path) -> None:
    create = ("tools", [("create_document", {"title": "Diffida Rossi contro Edilnord", "pages": [
        {"title": "Diffida a Edilnord S.r.l.", "blocks": [_para("Spett.le Edilnord, paghi 18.450,00 €.")]}]})])
    _, log, _ = _run(tmp_path, "Scrivi una diffida a Edilnord per 18.450,00 €.", [create])
    line = json.dumps(log, ensure_ascii=False)
    assert "Edilnord" not in line and "Rossi" not in line and "18.450" not in line
    for key, value in log.items():
        if key not in ("ts", "session", "run", "outcome"):
            assert isinstance(value, (bool, int, float, list, dict)), key


def test_refusals_are_classified_by_the_gate_never_by_their_words() -> None:
    assert {g.kind for g in CALL_GATES} <= set(Kind) and IDLE <= set(Kind)
    assert len({h.name for h in POST_REPLY_HOOKS}) == len(POST_REPLY_HOOKS)
    source = "\n".join(p.read_text("utf-8") for p in PACKAGE.glob("*.py"))
    assert "_REFUSALS" not in source and "_refusal_kind" not in source


_RUN_MODULES = ("runs.py", "admission.py", "dispatch.py", "gates.py", "hooks.py", "pipeline.py",
                "scheduler.py", "source_review.py")


@pytest.mark.parametrize("module", _RUN_MODULES)
def test_the_run_reads_sqlite_only_off_the_event_loop(module: str) -> None:
    """Inside a coroutine the library and the case file are reached only through asyncio.to_thread: a query on the
    loop stalls the pings and the streams of every other run."""

    def touches(node: ast.AST) -> bool:
        return (isinstance(node, ast.Attribute) and (node.attr in ("library", "store") or touches(node.value))) \
            or (isinstance(node, ast.Name) and node.id in ("library", "store"))

    tree = ast.parse((PACKAGE / module).read_text("utf-8"))
    found = []
    for function in (n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)):
        for call in (n for n in ast.walk(function) if isinstance(n, ast.Call)):
            name = ast.unparse(call.func)
            if name in ("asyncio.to_thread", "review_claims") or name.split(".")[-1][:1].isupper():
                continue  # the thread, the reviewed async boundary, and reference-only constructors
            if touches(call.func) or any(touches(a) for a in [*call.args, *(k.value for k in call.keywords)]):
                found.append(f"{function.name}: {ast.unparse(call)[:80]}")
    assert found == []


def test_an_old_reading_shrinks_to_the_start_of_its_summary() -> None:
    page = json.dumps({"ok": True, "summary": "perizia.pdf - 9 pagine:\n\n" + "testo della pagina " * 300})
    shrunk = json.loads(summary_only(page))
    assert len(shrunk["summary"]) <= SUMMARY_KEPT and shrunk["summary"].startswith("perizia.pdf - 9 pagine")
    assert summary_only(summary_only(page)) == summary_only(page)


def test_the_slot_gives_up_the_oldest_readings_first_and_only_as_many_as_needed(tmp_path: Path) -> None:
    settings = Settings(llm_url="http://unused", api_token="x" * 40, max_output_tokens=4096, max_steps=12,
                        document_budget_chars=24000, tool_result_budget_chars=16000, history_budget_chars=8000,
                        max_body_bytes=10**8, run_log=str(tmp_path / "runs.jsonl"),
                        legal_db=str(tmp_path / "none.sqlite"), lang_bias="", fascicoli_dir=str(tmp_path / "f"),
                        fascicolo_ttl_days=30, access_keys=str(tmp_path / "keys.tsv"), model="test", parallel=2,
                        ctx_per_slot=16384)
    model, library, store = ScriptedModel([]), Library(settings.legal_db), Store(settings.fascicoli_dir)
    reading = json.dumps({"ok": True, "summary": "x" * 9000})  # 3000 tokens with the scripted count
    call = [{"id": "c", "type": "function", "function": {"name": "leggi_allegato", "arguments": "{}"}}]
    messages: list[dict[str, Any]] = [{"role": "system", "content": "s"}, {"role": "user", "content": "scrivi"}]
    for _ in range(3):
        messages += [{"role": "assistant", "content": "", "tool_calls": call}, {"role": "tool", "content": reading}]
    full = asyncio.run(Admission(settings, model, library, store).count(messages))  # type: ignore[arg-type]
    # Room for all but one reading.
    tight = dataclasses.replace(settings, ctx_per_slot=full - 2000 + settings.max_output_tokens)
    asyncio.run(Admission(tight, model, library, store).fit(messages))  # type: ignore[arg-type]
    tools = [m["content"] for m in messages if m["role"] == "tool"]
    assert len(tools[0]) < 1000 and tools[1] == reading and tools[2] == reading


def test_a_consultation_is_let_through_while_its_shortest_answer_fits_the_slot(tmp_path: Path) -> None:
    # Measured (rfc/001): reserving each reading at its cap refused 11 of 11 consultations in a long drafting run.
    state = RunState(messages=[], consult_room=2 * CONSULT_MIN + 100)
    plan = Plan(session_id="s1", history=[], messages=[], prompt_tokens=0, trimmed=[])

    def call(name: str, args: dict[str, Any], parsed: list[Parsed] | None = None) -> Refusal | None:
        return asyncio.run(first_refusal(GateCall(plan, state, name, args, parsed or [], None, None)))  # type: ignore[arg-type]

    first = Parsed("c1", "leggi_allegato", {"allegato": "1", "pagine": "1-3"}, None)
    assert call("leggi_allegato", {"allegato": "1", "pagine": "1-3"}) is None
    assert call("cerca_negli_allegati", {"query": "nesso causale"}, [first]) is None  # two short answers fit
    second = Parsed("c2", "cerca_negli_allegati", {"query": "nesso causale"}, None)
    refused = call("cerca_fonti", {"query": "art. 2087 c.c."}, [first, second])
    assert refused is not None and refused.kind == Kind.SEARCH_LIMIT and "Scrivi ora" in refused.message


def test_a_consultation_answer_is_clipped_to_the_room_left() -> None:
    state = RunState(messages=[], consult_room=5000, consulted_chars=4000)
    assert state.consult_budget(16000) == 1000
    state.consulted_chars = 4900  # a second answer of the same message still says something
    assert state.consult_budget(16000) == CONSULT_MIN // 2
    assert RunState(messages=[]).consult_budget(16000) == 16000  # no limit: the configured budget


def test_with_no_room_for_an_answer_the_request_says_the_consultations_are_closed(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Offered and then refused, a consultation costs a step (rfc/001): the request says so before the model asks.
    # The tools stay listed: a shorter list re-reads the whole slot (rfc/003).
    monkeypatch.setattr(runs, "WRITE_ROOM_TOKENS", 10**6)  # the slot has no room left for consultations
    search = ("tools", [("cerca_fonti", {"query": "caparra confirmatoria"})])
    _, log, model = _run(tmp_path, "Spiegami la caparra confirmatoria.", [search, ("text", "La caparra...")])
    assert log["outcome"] == "done" and log["refused"] == {Kind.SEARCH_LIMIT: 1}
    assert SERVER_TOOLS <= model.tools[0] and model.tools[0] == model.tools[1]
    request = model.requests[0][-1]["content"]
    assert request.index("consultazioni sono chiuse") < request.index("RICHIESTA:")


def test_a_call_cut_at_the_output_limit_leaves_valid_history_and_asks_for_pages(tmp_path: Path) -> None:
    cut = ("cut", "create_document", '{"title": "Parere", "pages": [{"title": "Premessa", "blocks": [{"type": "par')
    create = ("tools", [("create_document", {"title": "Parere", "pages": [
        {"title": "Premessa", "blocks": [_para("Il parere riguarda la caparra.")]}]})])
    _, log, model = _run(tmp_path, "Scrivi un parere sulla caparra confirmatoria.", [cut, create])
    after = model.requests[1]
    sent = next(m for m in after if m["role"] == "assistant")["tool_calls"][0]["function"]["arguments"]
    assert sent == "{}"  # llama-server parses the history: the cut JSON would refuse every later step
    answer = json.loads(next(m for m in after if m["role"] == "tool")["content"])
    assert "troppo lunga" in answer["summary"] and "add_page" in answer["summary"]
    assert log["split"] is True and log["tools"] == {"create_document": 1}


def test_a_figure_read_with_cerca_fonti_is_written_without_a_rewrite(tmp_path: Path) -> None:
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) "
                     "VALUES('D.P.R. 115/2002', 'Spese di giustizia', 'urn', 'D.P.R.', '115', 2002, 1, 'normattiva-api')").lastrowid
    db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '13', 'Art. 13', 'Importi', "
               "'Il contributo unificato è dovuto nei seguenti importi: a) euro 43 per i processi di valore fino "
               "a euro 1.100')", (act,))
    db.commit()
    db.close()
    write = ("tools", [("create_document", {"title": "Nota sui costi", "pages": [{"title": "Costi", "blocks": [
        _para("Per le cause di valore fino a 1.100 € il contributo unificato è di 43 € (art. 13 D.P.R. "
              "115/2002).")]}]})])
    prompt = "Prepara un appunto per lo studio sul contributo unificato."
    _, guessed, _ = _run(tmp_path, prompt, [write], legal_db=path)
    assert guessed["refused"].get(Kind.FACTS) == 1  # from memory: sent back
    looked_up = ("tools", [("cerca_fonti", {"query": "art. 13 D.P.R. 115/2002"})])
    _, read, _ = _run(tmp_path, prompt, [looked_up, write], legal_db=path)
    assert Kind.FACTS not in read.get("refused", {}) and read["tools"]["create_document"] == 1


def test_searches_asked_again_after_two_refusals_close_the_consultations(tmp_path: Path) -> None:
    # Seen live: 11 refused cerca_fonti in a row, then "Mi fermo dopo 12 passaggi" with nothing written.
    searches = [("tools", [("cerca_fonti", {"query": f"caparra confirmatoria {i}"})]) for i in range(6)]
    _, log, model = _run(tmp_path, "Spiegami la caparra confirmatoria.", [*searches, ("text", "La caparra...")])
    assert log["refused"] == {Kind.SEARCH_LIMIT: 2}
    assert log["outcome"] == "done" and log["steps"] == 7
    assert model.tools[0] == model.tools[6]  # the same list: what the slot holds is read once (rfc/003)
    assert "consultazioni sono chiuse" in model.requests[6][-1]["content"]


def test_searches_asked_again_after_the_closure_get_an_answer_without_tools(tmp_path: Path) -> None:
    # Seen live (2026-11-12): asked on after the closure, 19 refused searches ended the run with nothing said.
    searches = [("tools", [("cerca_fonti", {"query": f"caparra confirmatoria {i}"})]) for i in range(7)]
    events, log, model = _run(tmp_path, "Spiegami la caparra confirmatoria.", [*searches, ("text", "La caparra...")])
    assert log["outcome"] == "done" and log["answerNow"] is True and log["steps"] == 8
    assert log["refused"] == {Kind.SEARCH_LIMIT: 3}
    assert model.choices == [None] * 7 + ["none"]
    assert model.tools[7] == model.tools[0]  # the same list: what the slot holds is read once (rfc/003)
    assert "non puoi più usare strumenti" in model.requests[7][-1]["content"]
    assert "La caparra..." in "".join(e["text"] for e in events if e["type"] == "text")


def test_a_call_written_as_text_when_none_is_parsed_is_never_shown(tmp_path: Path) -> None:
    searches = [("tools", [("cerca_fonti", {"query": f"caparra confirmatoria {i}"})]) for i in range(7)]
    call = "<tool_call> <function=cerca_fonti> <parameter=query> caparra </parameter> </function> </tool_call>"
    events, log, _ = _run(tmp_path, "Spiegami la caparra confirmatoria.", [*searches, ("text", call)],
                          stream_reply=True)
    assert log["outcome"] == "stuck" and log["answerNow"] is True
    assert "tool_call" not in "".join(e["text"] for e in events if e["type"] == "text")


@pytest.mark.parametrize("prewarm", [True, False])
def test_a_run_with_a_case_file_warms_it_only_when_asked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         prewarm: bool) -> None:
    warmed: list[str] = []

    class Provider:
        def __init__(self, store: Store, session: str) -> None:
            self.session = session

        def warm(self) -> tuple[str, int]:
            warmed.append(self.session)
            return "warm", 1

    monkeypatch.setattr(runs, "CaseProvider", Provider)
    Store(str(tmp_path / "f")).add("s1", "atto.txt", "text/plain", b"Credito del cliente di euro 700.", added=1)
    _run(tmp_path, "Quanto vale il credito del cliente?", [("text", "Euro 700.")], case_prewarm=prewarm)
    assert warmed == (["s1"] if prewarm else [])


def test_after_a_change_to_the_document_searches_asked_again_never_take_the_tools_away(tmp_path: Path) -> None:
    edit = ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("In difetto agiremo.")})])
    searches = [("tools", [("cerca_fonti", {"query": f"diffida {i}"})]) for i in range(7)]
    _, log, model = _run(tmp_path, "Correggi l'ultima riga della diffida.", [edit, *searches, ("text", "Fatto.")],
                         DOC)
    assert "answerNow" not in log and "none" not in model.choices


def test_two_unknown_tools_stop_before_the_twelve_step_limit(tmp_path: Path) -> None:
    calls = [("tools", [("export_xlsx", {})])] * 12
    events, log, model = _run(tmp_path, "Prepara una nota per il cliente.", calls)
    assert log["outcome"] == "stuck" and log["steps"] == 2
    assert len(model.requests) == 2
    assert "[missing_operation] il lavoro richiede uno strumento" in "".join(e["text"] for e in events
                                                                           if e["type"] == "text")


def test_secondary_capability_check_runs_only_after_main_calls_unknown_tool(tmp_path: Path) -> None:
    class Gate:
        def __init__(self) -> None:
            self.calls = 0

        async def refusal(self, request: dict[str, Any]) -> str:
            self.calls += 1
            assert request["prompt"] == "Prepara un foglio di calcolo."
            return "manca uno strumento per creare fogli di calcolo"

    gate = Gate()
    events, log, model = _run(tmp_path, "Prepara un foglio di calcolo.",
                              [("tools", [("export_xlsx", {})])], capability=gate)
    assert gate.calls == 1 and len(model.requests) == 1
    assert log["steps"] == 1 and log["outcome"] == "stuck"
    assert "[missing_operation] manca uno strumento per creare fogli di calcolo" in "".join(
        e["text"] for e in events if e["type"] == "text")


def test_the_steps_of_a_run_extend_one_another(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The slot's cache holds the longest common prefix: a step that rewrites what an earlier step sent, or that
    # changes the tools, is read again from the first changed token (rfc/003: 10,109 tokens in 11.7 s, live).
    # The first answer fills the room left: the consultations close mid-run.
    monkeypatch.setattr(RunState, "can_consult", lambda self, answers=1: not self.consulted)
    searches = [("tools", [("cerca_fonti", {"query": f"caparra confirmatoria {i}"})]) for i in range(2)]
    _, log, model = _run(tmp_path, "Spiegami la caparra confirmatoria.", [*searches, ("text", "La caparra...")])
    assert log["outcome"] == "done" and log["refused"] == {Kind.SEARCH_LIMIT: 1} and len(model.requests) == 3
    assert "consultazioni sono chiuse" in model.requests[1][-1]["content"]
    assert all(tools == model.tools[0] for tools in model.tools)
    for before, after in zip(model.requests, model.requests[1:]):
        assert after[:len(before)] == before


def test_the_last_reply_keeps_its_proposals_and_its_cards_digest() -> None:
    # "punto 1" points into the end of the reply before it, which a head-only clip took away.
    reply = ("Ho esaminato il contratto. " * 250 + "\n\nPosso procedere con:\n1. Diffida ad adempiere\n"
             "2. Ricorso per decreto ingiuntivo\n\n" + DIGEST_HEAD + " art. 1385 c.c.]\n- art. 1385 c.c.: caparra")
    older = "Analisi precedente. " * 200
    history = [{"role": "user", "text": "Analizza"}, {"role": "assistant", "text": older},
               {"role": "user", "text": "Cosa possiamo fare?"}, {"role": "assistant", "text": reply}]
    kept = trim_history(history, 10000)
    last = kept[-1]["content"]
    assert "1. Diffida ad adempiere" in last and "2. Ricorso" in last and last.startswith("Ho esaminato")
    assert len(last) <= LAST_REPLY_CHARS + 100
    assert explained_in(kept) == {"art. 1385 c.c."}
    assert kept[0]["role"] == "user" and sum(len(t["content"]) for t in kept) <= 10000 + 200


def _history_and_call(base: int, ctx: int) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """An old exchange of 1500 tokens, the last exchange, and a written document that leaves about 3000 tokens
    of the slot once the old exchange is gone (ScriptedModel counts 3 characters a token)."""
    history = [{"role": "user", "content": "Analizza il contratto"}, {"role": "assistant", "content": "a" * 4500},
               {"role": "user", "content": "Cosa proponi?"}, {"role": "assistant", "content": "1. Diffida"}]
    args = json.dumps({"title": "Diffida", "text": "d" * (3 * (ctx - base - 3000))})
    call = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "create_document", "arguments": args}}]}
    return history, call, {"role": "tool", "tool_call_id": "c1", "content": "ok"}


def test_a_later_step_drops_old_exchanges_then_writes_in_what_the_slot_has_left(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    admission = Admission(settings, ScriptedModel([]), Library(settings.legal_db), Store(settings.fascicoli_dir))  # type: ignore[arg-type]

    async def go() -> None:
        system, request = {"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": "Punto 1"}
        base = await admission.count([system, request])
        history, call, result = _history_and_call(base, settings.ctx_per_slot)
        messages = [system, *history, request, call, result]
        output = await admission.fit(messages, history=history)
        assert MIN_STEP_TOKENS <= output < settings.max_output_tokens
        assert history[0] not in messages and history[1] not in messages
        assert history[2] in messages and history[3] in messages  # the exchange "punto 1" points into
        # Fuller still: the last exchange goes too, and then the run stops with a clear message.
        call["tool_calls"][0]["function"]["arguments"] += "d" * 3 * 2000
        with pytest.raises(PreflightError):
            await admission.fit(messages, history=history)
        assert history[3] not in messages

    asyncio.run(go())


def test_a_reply_written_unseen_says_how_much_is_written_and_a_line_before_a_call_stays_quiet(tmp_path: Path) -> None:
    reply = "La diffida contiene la richiesta di pagamento del credito. " * 12
    events, _, _ = _run(tmp_path, "Spiegami la diffida.", [("tools", [("read_document", {})], "Leggo il documento."),
                                                           ("text", reply)], DOC)
    lines = [e for e in events if e["type"] == "status" and e["label"] == "Sto scrivendo"]
    assert len(lines) == 1 and lines[0]["kind"] == "writing" and lines[0]["detail"] == "circa 108 parole finora"
    assert events.index(lines[0]) < next(i for i, e in enumerate(events) if e["type"] == "text")


def test_a_structured_generation_says_how_much_it_has_written(tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scheduler, "HEARTBEAT_S", -1.0)  # every delta: the clock may not move
    engine = Scheduler(_settings(tmp_path), ScriptedModel([("text", '{"norme": "uno due tre"}')]))  # type: ignore[arg-type]

    async def go() -> list[dict[str, Any]]:
        return [e async for e in engine.structured([{"role": "system", "content": "s"}], {"type": "object"}, 100,
                                                    runs.RunMetrics(), progress=(runs.Step.NORMS, "Spiego le norme usate"))]

    events = asyncio.run(go())
    assert events[-2] == {"type": "status", "kind": "norms", "label": "Spiego le norme usate",
                          "detail": "circa 4 parole finora", "quiet": False}
    assert events[-1] == {"type": "json", "data": {"norme": "uno due tre"}}


def test_a_run_waiting_for_a_slot_keeps_its_stream_alive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scheduler, "HEARTBEAT_S", 0.01)
    queue = Scheduler(_settings(tmp_path, parallel=1), ScriptedModel([]))  # type: ignore[arg-type]

    async def go() -> None:
        pings: list[dict[str, Any]] = []

        async def wait() -> None:
            async for ping in queue.queue():
                pings.append(ping)

        async with queue.slot():
            waiting = asyncio.create_task(wait())
            await asyncio.sleep(0.1)
            assert not waiting.done() and len(pings) >= 3
        await asyncio.wait_for(waiting, 1)
        assert not queue._slots.locked()  # the pings never held the slot

    asyncio.run(go())


# -- a step the model fails (2026-11-11 audit: none of these branches of RunManager._run had a test) -----------

def _kinds(events: list[dict[str, Any]]) -> list[str]:
    return [e["kind"] for e in events if e["type"] == "status" and e["kind"] in ("retry", "split")]


def test_a_malformed_tool_call_is_sampled_again_and_the_run_goes_on(tmp_path: Path) -> None:
    events, log, _ = _run(tmp_path, "Qual è il credito?", [("error", "invalid tool call arguments"),
                                                            ("text", "Il credito è di 18.450,00 €.")], DOC)
    assert _kinds(events) == ["retry"] and log["outcome"] == "done"


def test_a_tool_call_that_stays_malformed_fails_the_run_unless_something_was_written(tmp_path: Path) -> None:
    broken = ("error", "invalid tool call arguments")
    events, log, _ = _run(tmp_path, "Qual è il credito?", [broken] * (runs.MAX_RESAMPLES + 1), DOC)
    assert _kinds(events) == ["retry"] * runs.MAX_RESAMPLES and log["outcome"] == "model_error"
    create = ("tools", [("create_document", {"title": "Nota", "pages": [
        {"title": "Credito", "blocks": [_para("Il credito è di 18.450 €.")]}]})])
    events, log, _ = _run(tmp_path, "Prepara una nota sul credito di 18.450 €.",
                          [create] + [broken] * (runs.MAX_RESAMPLES + 1))
    assert log["outcome"] == "partial" and not any(e["type"] == "error" for e in events)
    # The words are the voice's (rfc/039); the test voice writes back which moment spoke.
    assert "[last_edit_failed]" in "".join(e.get("text", "") for e in events if e["type"] == "text")


def test_a_call_cut_at_the_output_limit_is_split_and_gets_one_try_more(tmp_path: Path) -> None:
    cut = ("error", "tool call: parse error at column 7000: unexpected end of input")
    events, log, model = _run(tmp_path, "Qual è il credito?",
                              [cut] * (runs.MAX_RESAMPLES + 1) + [("text", "Il credito è di 18.450,00 €.")], DOC)
    assert _kinds(events) == ["split"] * (runs.MAX_RESAMPLES + 1) and log["outcome"] == "done"
    assert any(m["content"] == runs.SPLIT_NOTE for m in model.requests[1] if m["role"] == "user")


def test_a_flood_of_calls_tells_the_model_to_make_one(tmp_path: Path) -> None:
    flood = ("error", f"tool call {scheduler.FLOOD_MARK}")
    events, _, model = _run(tmp_path, "Qual è il credito?", [flood, ("text", "Il credito è di 18.450,00 €.")], DOC)
    assert _kinds(events) == ["retry"]
    assert any(m["content"] == runs.FLOOD_NOTE for m in model.requests[1] if m["role"] == "user")


def test_an_error_that_is_not_a_tool_call_is_not_sampled_again(tmp_path: Path) -> None:
    events, log, model = _run(tmp_path, "Qual è il credito?", [("error", "backend down"), ("text", "Mai.")], DOC)
    assert _kinds(events) == [] and log["outcome"] == "model_error" and len(model.requests) == 1


def test_the_step_limit_ends_the_run_saying_the_work_is_partial(tmp_path: Path) -> None:
    reads = [("tools", [("read_document", {})]), ("tools", [("read_document", {"page": 1})])]
    events, log, _ = _run(tmp_path, "Qual è il credito?", reads, DOC, max_steps=2)
    assert log["outcome"] == "step_limit" and log["steps"] == 2
    assert "[step_limit]" in "".join(e.get("text", "") for e in events if e["type"] == "text")
