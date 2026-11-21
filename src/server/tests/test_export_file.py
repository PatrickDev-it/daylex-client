"""export_file (rfc/051): one tool, offered to every run, for every format the app writes besides its PDF. The run's
app says which formats it writes; a call in any other is refused before the app sees it, and an app before rfc/051,
which declares none, keeps exporting PDF only."""

from __future__ import annotations

import asyncio
from pathlib import Path

from test_runs import DOC, _para, _run

from paperagent_server import tools
from paperagent_server.agent.capability import explicit_missing_operation, only_missing_operation
from paperagent_server.agent.gates import FINAL, GateCall, Kind, _format
from paperagent_server.agent.runstate import Plan, RunState
from paperagent_server.docsim import DocSim
from paperagent_server.protocol import RunRequest


def test_one_tool_names_every_format_and_leaves_the_pdf_to_export_pdf() -> None:
    spec = tools.BY_NAME["export_file"]
    assert spec.parameters["properties"]["format"]["enum"] == list(tools.EXPORT_FORMATS)
    assert spec.parameters["required"] == ["format"] and "pdf" not in tools.EXPORT_FORMATS
    assert tools.EXPORT_TOOLS == {"export_pdf", "export_file"}
    assert "export_file" in {t["function"]["name"] for t in tools.LLM_TOOLS}
    assert "export_file" in {t["name"] for t in tools.APP_TOOLS}
    assert "Excel (xlsx)" in tools.capability_catalog()


def _format_gate(formats: tuple[str, ...], name: str, args: dict[str, str]) -> str | None:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[],
                export_formats=frozenset(formats))
    return asyncio.run(_format(GateCall(plan, RunState(messages=[]), name, args, [], None, None)))  # type: ignore[arg-type]


def test_an_app_that_declares_no_format_is_told_to_update() -> None:
    refused = _format_gate((), "export_file", {"format": "docx"})
    assert refused and "aggiornare l'app" in refused and "docx" in refused
    assert _format_gate((), "export_pdf", {}) is None


def test_a_declared_format_passes_and_another_names_what_the_app_writes() -> None:
    assert _format_gate(("docx", "xlsx"), "export_file", {"format": "xlsx"}) is None
    refused = _format_gate(("docx",), "export_file", {"format": "xlsx"})
    assert refused and "scrive docx" in refused and "export_pdf" in refused
    assert Kind.FORMAT in FINAL


def test_a_format_this_server_does_not_know_never_refuses_the_request() -> None:
    assert RunRequest(sessionId="s", prompt="p").exportFormats == []
    assert RunRequest(sessionId="s", prompt="p", exportFormats=["docx", "pages"]).exportFormats == ["docx", "pages"]


def test_an_app_before_rfc051_never_receives_export_file(tmp_path: Path) -> None:
    events, log, _ = _run(tmp_path, "Esporta il documento in Word", [
        ("tools", [("export_file", {"format": "docx"})]),
        ("text", "Per esportare in Word occorre aggiornare l'app.")], DOC)
    assert not [e for e in events if e["type"] == "tool_call"]
    assert log["refused"] == {Kind.FORMAT: 1}


def test_an_app_that_writes_the_format_saves_the_file(tmp_path: Path) -> None:
    events, log, _ = _run(tmp_path, "Esporta il documento in Word", [
        ("tools", [("export_file", {"format": "docx"})]),
        ("text", "Ho salvato il documento in Word.")], DOC, export_formats=tools.EXPORT_FORMATS)
    assert [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call"] == [
        ("export_file", {"format": "docx"})]
    assert not log.get("refused")


def test_the_same_export_of_an_unchanged_document_is_asked_once(tmp_path: Path) -> None:
    """The app asks the lawyer where to save every export: the same one again, with nothing edited in between, is
    refused before the app sees it."""
    again = ("tools", [("export_file", {"format": "xlsx"})])
    events, log, _ = _run(tmp_path, "Esporta il documento in Excel", [
        again, ("tools", [("read_document", {})]), again,
        ("text", "Ho salvato il documento in Excel.")], DOC, export_formats=tools.EXPORT_FORMATS)
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["export_file", "read_document"]
    assert log["refused"] == {Kind.EXPORTED: 1}


def test_an_edit_after_the_export_lets_the_new_version_out(tmp_path: Path) -> None:
    export = ("tools", [("export_file", {"format": "docx"})])
    edit = ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("In difetto agiremo.")})])
    events, log, _ = _run(tmp_path, "Esporta in Word, poi correggi l'ultima riga ed esportala di nuovo", [
        export, edit, export, ("text", "Ho salvato le due versioni in Word.")], DOC,
        export_formats=tools.EXPORT_FORMATS)
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["export_file", "update_block", "export_file"]
    assert not log.get("refused")


def test_the_twin_saves_each_format_as_the_app_answers() -> None:
    sim = DocSim(DOC)
    assert sim.execute("export_file", {"format": "xlsx"}) == {
        "ok": True, "summary": "Salvato in C:/Users/avvocato/Documenti/documento.xlsx",
        "data": {"path": "C:/Users/avvocato/Documenti/documento.xlsx"}}
    assert sim.execute("export_pdf", {})["ok"] and sim.exported == ["xlsx", "pdf"]
    assert not sim.execute("export_file", {})["ok"]


def test_a_spreadsheet_is_missing_only_from_an_app_that_does_not_write_it() -> None:
    old = {"prompt": "Genera un file Excel con le scadenze della causa"}
    new = {**old, "exportFormats": list(tools.EXPORT_FORMATS)}
    assert explicit_missing_operation(old, full_web=False)
    assert not explicit_missing_operation(new, full_web=False)
    assert not explicit_missing_operation({"prompt": "Esporta il file csv delle fatture",
                                           "exportFormats": ["csv"]}, full_web=False)
    bare = {"prompt": "Esporta il foglio Excel e invia la PEC al cliente"}
    assert only_missing_operation(bare, full_web=False)
    declared = {**bare, "exportFormats": ["xlsx"]}
    assert explicit_missing_operation(declared, full_web=False) and not only_missing_operation(declared, full_web=False)
