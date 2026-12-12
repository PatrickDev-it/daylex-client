"""Defects of phase A: the notification date read off the wrong date, a page merged into a new document past the
gates, a failed matrix saved as a note, a regex that blocks the thread, a run left without DONE, llama timings."""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from test_omissions import library  # noqa: F401
from test_runs import _para, _run

from daylex_server.agent.gates import Kind
from daylex_server.agent.pipeline import Phases
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import Outcome, Phase, RunMetrics, RunState
from daylex_server.kit.llm import Completion, Timings, _apply_chunk
from daylex_server.legal import router, terms
from daylex_server.legal.library import Library

RESERVED = ("Redigi un atto di citazione per Mario Rossi contro Edilnord S.r.l. per il pagamento della fattura n. "
            "12/2026 di 18.450,00 €.\n\nNOTE RISERVATE: il cliente ha un pignoramento Equitalia in corso e vuole "
            "chiudere entro marzo.")
CLEAN = {"metadata": {"title": "Atto di citazione"}, "pages": [{"title": "Citazione", "blocks": [
    _para("Mario Rossi cita Edilnord S.r.l. per il pagamento della fattura n. 12/2026 di 18.450,00 €.")]}]}
LEAK = {"title": "Conclusioni", "blocks": [_para("Si chiede il pagamento: l'attore subisce un pignoramento.")]}


def test_a_private_quantity_is_checked_as_a_value_and_unit_before_writing(tmp_path: Path) -> None:
    request = ("Redigi un atto di citazione. Il 15 marzo sono state pagate due mensilità.\n\n"
               "NOTE RISERVATE: il cliente accetterebbe quindici mensilità.")
    doc = {"metadata": {"title": "Citazione"}, "pages": [{"title": "Conclusioni", "blocks": [
        _para("Si chiede il pagamento di 15 mensilità.")]}]}
    events, log, _ = _run(tmp_path, request, [("tools", [("create_document", doc)])])
    assert log["refused"].get(Kind.PRIVATE) == 1
    assert not any(e["type"] == "tool_call" for e in events)


def test_a_public_quantity_can_be_repeated_even_when_the_internal_notes_mention_it() -> None:
    from daylex_server.agent.checks import private_leak

    request = ("FASCICOLO: il contratto prevede quindici mensilità.\n\n"
               "NOTE RISERVATE: accetterebbe 15 mensilità o quattro rate.")
    assert private_leak(request, "Si invoca il pagamento di 15 mensilità.") is None
    assert private_leak(request, "Si invoca il pagamento in 4 rate.", "rate di pagamento")


def test_a_reserved_fact_in_a_separate_create_document_is_refused(tmp_path: Path) -> None:
    leaked = {**CLEAN, "pages": [*CLEAN["pages"], LEAK]}
    _, log, _ = _run(tmp_path, RESERVED, [("tools", [("create_document", leaked)])])
    assert log["refused"].get(Kind.PRIVATE) == 1


def test_a_reserved_fact_in_a_page_merged_into_a_new_document_never_reaches_the_app(tmp_path: Path) -> None:
    step = ("tools", [("create_document", CLEAN), ("add_page", {"page": LEAK})])
    events, log, _ = _run(tmp_path, RESERVED, [step])
    sent = [e for e in events if e["type"] == "tool_call"]
    assert sent and all("pignoramento" not in str(e["arguments"]) for e in sent)
    assert log["refused"].get(Kind.PRIVATE) == 1


def test_a_clean_page_still_joins_the_new_document(tmp_path: Path) -> None:
    page = {"title": "Conclusioni", "blocks": [_para("Si chiede la condanna di Edilnord S.r.l. al pagamento.")]}
    events, _, _ = _run(tmp_path, RESERVED, [("tools", [("create_document", CLEAN), ("add_page", {"page": page})])])
    sent = [e for e in events if e["type"] == "tool_call"]
    assert [e["name"] for e in sent] == ["create_document"]
    assert [p["title"] for p in sent[0]["arguments"]["pages"]] == ["Citazione", "Conclusioni"]


class _Store:
    def __init__(self) -> None:
        self.saved: dict[str, Any] = {}

    def note(self, session: str, key: str) -> Any:
        return self.saved.get(key)

    def outline(self, session: str, index: int) -> tuple[list[Any], list[Any]]:
        return [], []

    def save_note(self, session: str, key: str, data: Any) -> None:
        self.saved[key] = data


class _Scheduler:
    settings = SimpleNamespace(model="test", llm_build="test")

    def __init__(self, data: list[Any]) -> None:
        self.data = data

    async def gather(self, jobs: list[Any], metrics: Any, *, phase: Any) -> AsyncIterator[dict[str, Any]]:
        for i, _ in enumerate(jobs):
            yield {"type": "part", "index": i, "data": self.data[i]}


def _matrix(data: list[Any]) -> tuple[_Store, Any]:
    store = _Store()
    phases = Phases(_Scheduler(data), None, None, store)  # type: ignore[arg-type]
    run = SimpleNamespace(plan=SimpleNamespace(session_id="s1", prompt="Analizza la sentenza."), metrics=None,
                          state=SimpleNamespace(matrices={}))
    pages = [(1, "sentenza.pdf", 1, "La Corte rigetta il ricorso e condanna alle spese.")]

    async def go() -> None:
        async with aclosing(phases._matrix_of(run, pages, 1, "Cass. 1/2026")) as events:  # type: ignore[arg-type]
            async for _ in events:
                pass

    asyncio.run(go())
    return store, run


def test_a_matrix_whose_extraction_failed_is_not_saved() -> None:
    store, run = _matrix([None])
    assert store.saved == {} and 1 in run.state.matrices


def test_a_matrix_read_in_full_is_saved() -> None:
    store, _ = _matrix([{}])
    assert len(store.saved) == 1


OLD_DI = re.compile(r"(?=.*\bdecret\w*\s+ingiuntiv)(?=.*\boppo)|\bd\.i\..{0,60}\boppo|\boppo\w*.{0,40}\bd\.i\.",
                    re.IGNORECASE | re.DOTALL)


def test_the_opposition_pattern_matches_what_it_matched() -> None:
    texts = ["Opposizione al decreto ingiuntivo n. 12/2026", "decreto\ningiuntivo notificato ieri.\n\nVoglio opporm",
             "Il D.I. è stato notificato, faccio opposizione", "opposizione al d.i. del tribunale",
             "Decreti ingiuntivi e opponibilità", "decreto ingiuntivo senza nulla", "opposizione a precetto",
             "d.i. " + "x" * 61 + " oppo", "oppo" + "x" * 41 + " d.i.", "", "D.I. opposto"]
    for text in texts:
        assert bool(terms.DI_OPPOSITION.search(text)) == bool(OLD_DI.search(text)), text


def test_the_opposition_pattern_reads_a_long_request_quickly() -> None:
    text = "Il cliente ci chiede un parere sul contratto di appalto e sui lavori eseguiti. " * 500
    start = time.perf_counter()
    assert terms.DI_OPPOSITION.search(text + "decreto ingiuntivo") is None
    assert time.perf_counter() - start < 0.2


DI_YESTERDAY = "Opposizione al decreto ingiuntivo del 05/01/2026, notificato via PEC ieri: prepara l'atto."


def test_a_notification_yesterday_counts_from_yesterday() -> None:
    assert terms.computed_deadline(DI_YESTERDAY, today="24/10/2026") == date(2026, 12, 2)
    shown = terms.computed(DI_YESTERDAY, today="24/10/2026")
    assert "notifica del 23/10/2026" in shown and "scadenza 02/12/2026" in shown


def test_without_today_a_relative_notification_is_not_a_date() -> None:
    assert terms.computed_deadline(DI_YESTERDAY) is None
    assert "16/02/2026" not in terms.computed(DI_YESTERDAY) and "TERMINI (dal server)" in terms.computed(DI_YESTERDAY)


def test_the_date_of_the_decree_is_not_its_notification() -> None:
    for prompt in ("Decreto ingiuntivo del 05/01/2026, notificato a mezzo PEC: prepara l'opposizione.",
                   "Il decreto ingiuntivo emesso dal Tribunale di Milano il 05/01/2026 ci è stato notificato: "
                   "opposizione.",
                   "Ci hanno notificato il decreto ingiuntivo dell'8 gennaio 2026, prepara l'opposizione."):
        assert terms.computed_deadline(prompt, today="24/10/2026") is None, prompt


def test_a_written_notification_date_still_counts() -> None:
    for prompt in ("Opposizione al decreto ingiuntivo notificato il 10/01/2026.",
                   "Il 10/01/2026 ci è stato notificato il decreto ingiuntivo: prepara l'opposizione.",
                   "Decreto ingiuntivo del 05/01/2026 notificato il 10/01/2026: opposizione."):
        assert terms.computed_deadline(prompt, today="24/10/2026") == date(2026, 2, 19), prompt


def test_the_date_closing_the_sentence_before_is_not_the_notification() -> None:
    attached = ("Data della ripresa: 3 ottobre 2025. \n\nPagina 16.\nRelata di notifica: il decreto e il ricorso sono "
                "stati notificati a Laura Rossani il 2 novembre 2026.")
    assert terms.computed_deadline("redigi l'opposizione al decreto ingiuntivo", attached) == date(2026, 12, 14)
    assert terms.computed_deadline("Perizia del 3 ottobre 2025. Notificato il decreto ingiuntivo: opposizione.") is None
    assert terms.computed_deadline("Alla Beta S.r.l. il 10/01/2026 è stato notificato il decreto ingiuntivo: "
                                   "opposizione.") == date(2026, 2, 19)


def test_a_labour_case_has_no_summer_suspension() -> None:
    labour = "Opposizione al decreto ingiuntivo per differenze retributive del lavoratore, notificato il 10/07/2026."
    assert terms.computed_deadline(labour) == date(2026, 8, 19)
    assert "nessuna sospensione feriale" in terms.computed(labour)
    plain = "Opposizione al decreto ingiuntivo per forniture, notificato il 10/07/2026."
    assert terms.computed_deadline(plain) == date(2026, 9, 21)
    assert "Già applicate la sospensione feriale 1-31 agosto" in terms.computed(plain)


def test_the_router_counts_a_relative_notification_from_the_runs_day(library: Library) -> None:  # noqa: F811
    shown = router.sources_for(library, DI_YESTERDAY, "", [], today="24/10/2026")
    assert "scadenza 02/12/2026" in shown and "16/02/2026" not in shown


def test_a_run_counts_a_relative_notification_from_its_day(tmp_path: Path, library: Library) -> None:  # noqa: F811
    _, _, model = _run(tmp_path, DI_YESTERDAY, [("text", "Fatto.")], legal_db=tmp_path / "legal.sqlite")
    sent = json.dumps(model.requests[0], ensure_ascii=False)
    assert "scadenza 16/11/2026" in sent and "16/02/2026" not in sent


def test_a_norms_card_that_breaks_still_ends_the_run_as_done(tmp_path: Path, monkeypatch: Any) -> None:
    async def broken(self: Any, run: Any, reply: str, calls: Any) -> AsyncIterator[dict[str, Any]]:
        raise sqlite3.OperationalError("database disk image is malformed")
        yield {}

    monkeypatch.setattr(Phases, "explain", broken)
    events, log, _ = _run(tmp_path, "Scrivi due righe di saluto al cliente.", [("text", "Fatto.")])
    assert events[-1]["type"] == "done"
    assert log["outcome"] == "done" and log["norms"] == "failed"


def test_a_norms_card_prepared_alongside_that_broke_still_ends_the_run_as_done() -> None:
    async def go() -> tuple[list[dict[str, Any]], Any]:
        async def broken() -> list[dict[str, Any]]:
            raise sqlite3.OperationalError("database disk image is malformed")

        job = asyncio.create_task(broken())
        await asyncio.sleep(0)
        run = SimpleNamespace(plan=SimpleNamespace(reading=False, request='', brief=None),
                              state=SimpleNamespace(outcome=None, norms_job=job, reply=[], calls=[], evidence_audit={}),
                              metrics=SimpleNamespace(norms=None))
        manager = SimpleNamespace(phases=None)
        manager._norms = lambda r, fresh: RunManager._norms(manager, r, fresh)  # type: ignore[arg-type]
        async with aclosing(RunManager._end(manager, run, Outcome.DONE, report=False, norms=True)) as events:  # type: ignore[arg-type]
            return [e async for e in events], run

    events, run = asyncio.run(go())
    assert events[-1]["type"] == "done" and run.metrics.norms == "failed"


USAGE_CHUNK = {"choices": [], "usage": {"completion_tokens": 2, "prompt_tokens": 54, "total_tokens": 56},
               "timings": {"cache_n": 40, "prompt_n": 14, "prompt_ms": 324.872, "prompt_per_token_ms": 6.01,
                           "prompt_per_second": 166.2, "predicted_n": 2, "predicted_ms": 32.062,
                           "predicted_per_token_ms": 32.062, "predicted_per_second": 31.19}}


def test_the_usage_chunk_carries_llamas_timings() -> None:
    result = Completion()
    list(_apply_chunk(USAGE_CHUNK, result, {}))
    assert result.prompt_tokens == 54
    assert result.timings == Timings(cached_tokens=40, prompt_ms=324.872, predicted_ms=32.062)


def test_timings_that_are_not_numbers_are_not_kept() -> None:
    for timings in ({"cache_n": "40", "prompt_ms": 1.0, "predicted_ms": 1.0}, {"prompt_ms": 1.0}, "fast",
                    {"cache_n": True, "prompt_ms": 1.0, "predicted_ms": 1.0}):
        result = Completion()
        list(_apply_chunk({**USAGE_CHUNK, "timings": timings}, result, {}))
        assert result.timings is None, timings


def test_a_runs_log_line_sums_the_timings_of_its_completions() -> None:
    metrics = RunMetrics()
    metrics.account(Completion(timings=Timings(40, 324.872, 32.062)), Phase.STEP)
    metrics.account(Completion(timings=Timings(1000, 80.4, 1500.6)), Phase.STEP)
    metrics.account(Completion(), Phase.STEP)
    line = metrics.entry(RunState(messages=[]))
    assert (line["cachedTokens"], line["promptMs"], line["predictedMs"]) == (1040, 405, 1533)


def test_a_run_without_timings_keeps_its_log_line_as_it_was() -> None:
    metrics = RunMetrics()
    metrics.account(Completion(prompt_tokens=10, completion_tokens=5), Phase.STEP)
    assert not {"cachedTokens", "promptMs", "predictedMs"} & set(metrics.entry(RunState(messages=[])))
