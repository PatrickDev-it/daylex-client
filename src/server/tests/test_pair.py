"""The pair's second model (rfc/060 §7): what it is configured with, which of its findings stand, which steps it
writes, and a run whose work it sends back - end to end on two scripted models."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from contextlib import aclosing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_config import deploy_env
from test_runs import DOC, ScriptedModel, _para, _run, _settings
from test_voice import speaking

from daylex_server import app as api
from daylex_server.agent import pair
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import Phase
from daylex_server.agent.scheduler import Scheduler
from daylex_server.casefile.fascicolo import Store
from daylex_server.docsim import DocSim
from daylex_server.kit.config import ConfigError, Settings
from daylex_server.legal.library import Library

PARTNER = {"PARTNER_LLM_URL": "http://127.0.0.1:8095", "PARTNER_MODEL": "gemma-4-12b"}


def test_the_partner_comes_with_its_model_its_roles_and_a_loopback_address() -> None:
    settings = Settings.from_env(deploy_env(**PARTNER, PAIR_ROLES="review, repair", PARTNER_LANG_BIAS="/b.json"))
    assert (settings.partner_llm_url, settings.partner_model, settings.partner_lang_bias) == (
        "http://127.0.0.1:8095", "gemma-4-12b", "/b.json")
    assert settings.pair_roles == {"review", "repair"}
    assert Settings.from_env(deploy_env()).pair_roles == frozenset()
    for wrong, named in (({"PARTNER_LLM_URL": "http://127.0.0.1:8095"}, "PARTNER_MODEL"),
                         ({**PARTNER, "PAIR_ROLES": "review,vote"}, "vote"),
                         ({"PAIR_ROLES": "review"}, "PAIR_ROLES"),
                         ({**PARTNER, "PARTNER_LLM_URL": "http://10.0.0.2:8095"}, "PARTNER_LLM_URL")):
        with pytest.raises(ConfigError, match=named):
            Settings.from_env(deploy_env(**wrong))


REQUEST = ("Crea una scheda. Riporta «Scadenza: non determinabile» e il riferimento PRATICA-701-42; "
           "importo dichiarato 17000 euro.")
WRITTEN = "Riferimento PRATICA-701-42. Importo 17.000,00 €. Scadenza: da determinare."


def _row(asked: str, shown: str = "", problem: str = "manca") -> dict[str, str]:
    return {"richiesta": asked, "documento": shown, "problema": problem}


def test_a_finding_stands_only_on_quotes_found_where_it_says() -> None:
    data = {"requisiti": [
        _row("Riporta «Scadenza: non determinabile»", "Scadenza: da determinare"),
        _row("Riporta la data di consegna"),  # not in the request
        _row("il riferimento PRATICA-701-42", "Riferimento PRATICA-999"),  # not in the document
        _row("importo dichiarato 17000 euro"),  # the document has it, written as a sum
        _row("il riferimento PRATICA-701-42", "", ""),  # no problem named
    ], "affermazioni": [{"risposta": "La bozza è pronta", "problema": "la scadenza è diversa"},
                        {"risposta": "Ho inserito la data", "problema": "non c'è"}]}
    found, counts = pair.validate(data, REQUEST, WRITTEN, "La bozza è pronta nell'editor.")
    assert [(f.kind, f.quote) for f in found] == [("requisito", "Riporta «Scadenza: non determinabile»"),
                                                  ("affermazione", "La bozza è pronta")]
    assert counts == {"rows": 7, "kept": 2, "void": 5}
    assert pair.validate("not json", REQUEST, WRITTEN, "") == ([], {"rows": 0, "kept": 0, "void": 0})


def test_content_called_missing_that_the_document_holds_is_not_missing() -> None:
    assert pair.held("Riporta «Scadenza: non determinabile»", "Scadenza: non determinabile.")
    assert not pair.held("Riporta «Scadenza: non determinabile»", WRITTEN)
    assert pair.held("riferimento PRATICA-701-42; importo dichiarato 17000 euro", WRITTEN)
    assert pair.held("Scadenza: da determinare", WRITTEN)  # the very words, without quotes
    assert not pair.held("una tabella di due colonne", WRITTEN)  # nothing to decide it here


def test_the_note_quotes_each_point_for_the_writer() -> None:
    note = pair.note([pair.Finding("requisito", "Riporta «Scadenza: non determinabile»", "scritto diverso",
                                   "Scadenza: da determinare"), pair.Finding("affermazione", "È pronta", "non lo è")])
    assert note.splitlines()[1:3] == [
        "- Richiesta «Riporta «Scadenza: non determinabile»»: scritto diverso Nel documento: «Scadenza: da determinare».",
        "- Risposta «È pronta»: non lo è"]
    assert note.startswith(pair.NOTE_HEAD) and note.endswith(pair.NOTE_TAIL)


def test_the_partner_writes_the_repairs_when_that_is_its_role_and_its_slots_hold_them(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    first, second = Scheduler(settings, ScriptedModel([])), Scheduler(settings, ScriptedModel([]))  # type: ignore[arg-type]
    both = pair.Pair(second, first, frozenset({"review", "repair"}))
    assert both.writer(Phase.REPAIR, False) is second and both.writer(Phase.PROVENANCE_REPAIR, False) is second
    assert both.writer(Phase.STEP, True) is second and both.writer(Phase.STEP, False) is first
    assert pair.Pair(second, first, frozenset({"review"})).writer(Phase.REPAIR, True) is first
    small = Scheduler(dataclasses.replace(settings, ctx_per_slot=8192), ScriptedModel([]))  # type: ignore[arg-type]
    assert pair.Pair(small, first, frozenset({"repair"})).writer(Phase.REPAIR, False) is first
    with pytest.raises(ValueError):
        pair.Pair(second, first, frozenset())


ASKED = "Aggiungi in fondo un paragrafo che chieda la restituzione dei documenti originali."
WRONG = _para("Si chiede il pagamento degli interessi.")
FIXED = _para("Si chiede la restituzione dei documenti originali.")


def _review(*rows: dict[str, str]) -> tuple[str, str]:
    return ("text", json.dumps({"requisiti": list(rows), "affermazioni": []}, ensure_ascii=False))


def _paired(tmp_path: Path, first: list[tuple[Any, ...]], second: list[tuple[Any, ...]] | None,
            roles: str, prompt: str = ASKED, document: dict[str, Any] | None = DOC
            ) -> tuple[dict[str, Any], ScriptedModel, ScriptedModel | None]:
    """One run of `prompt` on `document`; `second` scripts the partner on its own server, None reads with the first
    model."""
    settings = dataclasses.replace(_settings(tmp_path), pair_roles=frozenset(roles.split(",")))
    model, partner = ScriptedModel(first), None if second is None else ScriptedModel(second)
    manager = RunManager(settings, model, Library(settings.legal_db), Store(settings.fascicoli_dir),  # type: ignore[arg-type]
                         today=lambda: "06/10/2026",
                         partner=None if partner is None else Scheduler(settings, partner))  # type: ignore[arg-type]
    speaking(manager)
    app = DocSim(document)

    async def go() -> None:
        plan = await manager.prepare({"sessionId": "s1", "prompt": prompt, "document": document, "history": [],
                                      "attachments": [], "exportFormats": []})
        async with aclosing(manager.execute(plan)) as stream:
            async for event in stream:
                if event["type"] == "tool_call":
                    manager.submit_tool_result("s1", event["id"], app.execute(event["name"], event["arguments"]))

    asyncio.run(go())
    return json.loads((tmp_path / "runs.jsonl").read_text("utf-8").splitlines()[-1]), model, partner


INSERT = ("tools", [("insert_block", {"page": 1, "position": 4, "block": WRONG})])
SAID = ("text", "Ho aggiunto il paragrafo richiesto.")


def test_the_partner_sends_back_what_it_found_and_writes_the_repair(tmp_path: Path) -> None:
    found = _row("un paragrafo che chieda la restituzione dei documenti originali", WRONG["text"],
                 "il paragrafo chiede gli interessi")
    update = ("tools", [("update_block", {"page": 1, "block": 4, "content": FIXED})])
    log, model, partner = _paired(tmp_path, [INSERT, SAID, ("text", "Ho corretto il paragrafo.")],
                                  [_review(found), update], "review,repair")
    assert "pair_review" in log["followUps"] and log["outcome"] == "done"
    assert {k: log["pair"][k] for k in ("reviewed", "kept", "void", "steps")} == {
        "reviewed": 1, "kept": 1, "void": 0, "steps": 1}
    assert partner is not None and partner.requests[0][0]["content"] == pair.SYSTEM
    sent_back = partner.requests[1][-1]["content"]
    assert pair.NOTE_HEAD in sent_back and "il paragrafo chiede gli interessi" in sent_back
    assert len(model.requests) == 3 and not any(pair.SYSTEM == m.get("content") for m in model.requests[2])


FOUND = _row("un paragrafo che chieda la restituzione dei documenti originali", WRONG["text"],
             "il paragrafo chiede gli interessi")
CLAIMED = ("text", "Ho corretto il paragrafo.")
UPDATE = ("tools", [("update_block", {"page": 1, "block": 4, "content": FIXED})])


def test_a_correction_claimed_after_a_send_back_is_held_to_the_edits_made_since(tmp_path: Path) -> None:
    """The work was sent back and the reply says it corrected it with no call since: the edits of the first pass do
    not back that claim. The reply goes back once, and the correction then made ends the run as done."""
    log, model, _ = _paired(tmp_path, [INSERT, SAID, CLAIMED, UPDATE, CLAIMED], [_review(FOUND)], "review")
    assert log["outcome"] == "done" and log["repairAttempts"]["edit_claim"] == 1 and log["tools"]["update_block"] == 1
    assert len(model.requests) == 5 and "nessuna modifica" in model.requests[3][-1]["content"]


def test_a_correction_claimed_twice_with_no_edit_is_not_a_done_run(tmp_path: Path) -> None:
    log, model, _ = _paired(tmp_path, [INSERT, SAID, CLAIMED, CLAIMED], [_review(FOUND)], "review")
    assert log["outcome"] == "partial" and log["repairAttempts"]["edit_claim"] == 1 and len(model.requests) == 4


def test_a_document_created_in_the_run_holds_a_later_claim_to_the_edits_made_since(tmp_path: Path) -> None:
    create = ("tools", [("create_document", {"title": "Richiesta", "pages": [{"title": "Richiesta", "blocks": [
        WRONG]}]})])
    claimed = ("text", "Ho corretto la richiesta.")
    log, _, _ = _paired(tmp_path, [create, ("text", "Ho preparato la richiesta."), claimed, claimed],
                        [_review({**FOUND, "richiesta": "chieda la restituzione dei documenti originali"})], "review",
                        prompt="Prepara una richiesta che chieda la restituzione dei documenti originali.",
                        document=None)
    assert "pair_review" in log["followUps"] and log["outcome"] == "partial"


def test_a_send_back_on_the_reply_alone_leaves_the_edits_before_it_standing(tmp_path: Path) -> None:
    """A reply the check sent back for its own words restates the edits made before: they back it."""
    english = ("text", "I have added the requested paragraph at the end of the letter, as you asked.")
    _, log, _ = _run(tmp_path, ASKED, [INSERT, english, SAID], DOC)
    assert "relanguage" in log["followUps"] and log["outcome"] == "done"
    assert "edit_claim" not in log.get("repairAttempts", {})


def test_a_finding_the_document_disproves_leaves_the_work_as_written(tmp_path: Path) -> None:
    wrong = _row("un paragrafo che chieda la restituzione dei documenti originali", "In difetto si agirà per vie legali.")
    log, model, _ = _paired(tmp_path, [INSERT, SAID], [_review(wrong)], "review,repair")
    assert "pair_review" not in log.get("followUps", []) and log["pair"]["void"] == 1 and len(model.requests) == 2


def test_a_partner_that_fails_leaves_the_work_as_written_and_is_counted(tmp_path: Path) -> None:
    log, _, _ = _paired(tmp_path, [INSERT, SAID], [("error", "connection reset")], "review")
    assert log["outcome"] == "done" and log["pair"]["failed"] == 1 and "pair_review" not in log.get("followUps", [])


def test_with_its_own_address_the_first_model_reads_its_work_a_second_time(tmp_path: Path) -> None:
    log, model, _ = _paired(tmp_path, [INSERT, SAID, _review()], None, "review,repair")
    assert model.requests[2][0]["content"] == pair.SYSTEM
    assert log["pair"]["kept"] == 0 and "steps" not in log["pair"]


def test_the_app_sizes_the_partner_from_its_own_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    async def props(url: str, wait_s: float = 0.0) -> dict[str, Any]:
        asked.append(url)
        return {"total_slots": 2 if url == PARTNER["PARTNER_LLM_URL"] else 4, "model_alias": url[-4:],
                "build_info": "b1", "default_generation_settings": {"n_ctx": 16384}}

    async def warm(self: RunManager) -> bool:
        return True

    monkeypatch.setattr(api, "model_server_props", props)
    monkeypatch.setattr(RunManager, "warm_up", warm)
    base = dataclasses.replace(_settings(tmp_path), pair_roles=frozenset({"review"}), partner_model="gemma-4-12b")
    with TestClient(api.create_app(dataclasses.replace(base, partner_llm_url=PARTNER["PARTNER_LLM_URL"]))) as client:
        runs = client.app.state.runs
        assert runs.pair.first is runs.scheduler and runs.pair.partner.settings.llm_url == PARTNER["PARTNER_LLM_URL"]
        assert (runs.pair.partner.settings.parallel, runs.pair.partner.settings.model) == (2, "8095")
    with TestClient(api.create_app(dataclasses.replace(base, partner_llm_url=base.llm_url))) as client:
        assert client.app.state.runs.pair.partner is client.app.state.runs.scheduler
    assert asked == [base.llm_url, PARTNER["PARTNER_LLM_URL"], base.llm_url]
