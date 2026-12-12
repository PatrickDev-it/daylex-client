"""rfc/046 B2: the intake filter without a wasted read (INTAKE_SLOT, INTAKE_PREFIX).

Measured 2026-11-12: the filter runs before every run, serially. llama.cpp at the deployed commit (7fe450e) reads
`id_slot` from the request body, and holds a request for a busy slot until that slot frees (server-context.cpp,
get_available_slot and the "requested slot is unavailable, defer task" branch): so with either switch on the API
places every generation itself, in a slot it knows is free, and never asks for one blindly.
(a) the filter has a slot of its own, where its fixed prompt stays read; (b) the filter starts as the run's first
request and in the slot the run will use, so the run resumes from what the filter read. The filter decides on the
same words either way: only where they stand in the request changes, and the tests below show it.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_runs import ScriptedModel, _settings

from daylex_server.agent.admission import opening
from daylex_server.agent.capability import _CATALOG
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import Phase, RunMetrics
from daylex_server.agent.scheduler import Scheduler
from daylex_server.agent.scope import IntentGate
from daylex_server.casefile.fascicolo import Store
from daylex_server.kit.llm import LlmClient, LlmError
from daylex_server.legal.library import Library

HISTORY = [{"role": "user", "text": "cosa dice il decreto"}, {"role": "assistant", "text": "Il decreto ingiunge."}]


def _scheduler(tmp_path: Path, **switches: bool) -> Scheduler:
    return Scheduler(dataclasses.replace(_settings(tmp_path, parallel=4), **switches), ScriptedModel([]))  # type: ignore[arg-type]


def test_without_the_switches_llama_server_chooses_the_slot(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        async with scheduler.slot("s1", intake=True) as placed:
            assert placed is None
    asyncio.run(go())


def test_the_filter_has_a_slot_of_its_own_and_never_waits_for_it(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path, intake_slot=True)
        async with scheduler.slot(intake=True, key="s1") as filtered:
            assert filtered == 3
        async with scheduler.slot("a") as a, scheduler.slot("b") as b, scheduler.slot("c") as c:
            assert 3 not in {a, b, c}
            async with scheduler.slot("d") as d:
                assert d == 3
        async with scheduler.slot(intake=True) as first, scheduler.slot(intake=True) as second:
            assert first == 3 and second != 3
        async with scheduler.slot("a") as again:
            assert again == a
    asyncio.run(go())


def test_the_run_follows_the_filter_into_its_slot(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path, intake_prefix=True)
        async with scheduler.slot("s1", intake=True) as filtered:
            pass
        async with scheduler.slot("s2") as other:
            assert other != filtered
        async with scheduler.slot("s1") as run:
            assert run == filtered
    asyncio.run(go())


def test_the_slot_reaches_the_model_server_as_id_slot(tmp_path: Path) -> None:
    sent: list[dict[str, Any]] = []

    def chat(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text="data: [DONE]\n\n")

    async def go() -> None:
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(chat), base_url="http://unused")
        try:
            for slot in (2, None):
                async for _ in client.stream([{"role": "user", "content": "x"}], [], 8, slot=slot):
                    pass
        finally:
            await client.close()
    asyncio.run(go())
    assert sent[0]["id_slot"] == 2 and "id_slot" not in sent[1]


def test_tasks_that_run_at_once_write_in_slots_in_a_row(tmp_path: Path) -> None:
    """rfc/115 §4: llama-server decodes in one batch only slots whose numbers follow one another, so the tasks of
    one call are placed in such a row, where it chooses every other slot."""
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        async with scheduler.row(["s1", "s1#1"]):
            async with scheduler.slot("s1") as first, scheduler.slot("s1#1") as second:
                assert (first, second) == (0, 1)
                async with scheduler.slot("s2") as other:
                    assert other is None
            # What a task asks under no name stays in the row, and the task finds its own slot again.
            async with scheduler.slot("s1#1") as second, scheduler.slot() as query:
                assert (second, query) == (1, 0)
            async with scheduler.slot("s1") as first:
                assert first == 0
            # A slot of the row llama-server has since given to someone else is never asked for.
            scheduler.llm.busy = {0}  # type: ignore[attr-defined]
            async with scheduler.slot("s1") as first, scheduler.slot("s1#1") as second:
                assert (first, second) == (1, None)
            # One row at a time: a second call's tasks are left to llama-server, and the first keeps its own.
            scheduler.llm.busy = set()  # type: ignore[attr-defined]
            async with (scheduler.row(["s2", "s2#1"]), scheduler.slot("s2") as other,
                        scheduler.slot("s1#1") as second):
                assert (other, second) == (None, 1)
        async with scheduler.slot("s1") as after:
            assert after is None
    asyncio.run(go())


@pytest.mark.parametrize(("busy", "tasks", "row"), [
    (set(), 2, [0, 1]), ({1}, 2, [2, 3]), ({0}, 2, [1, 2]), ({3}, 2, [1, 2]), ({3}, 3, [0, 1, 2]), ({0}, 3, [1, 2, 3]),
    ({1, 2}, 2, []), ({1}, 3, []), (set(), 1, [])])
def test_the_row_is_where_llama_server_is_free_and_beside_what_it_generates(tmp_path: Path, busy: set[int],
                                                                             tasks: int, row: list[int]) -> None:
    async def go() -> list[int | None]:
        scheduler = _scheduler(tmp_path)
        scheduler.llm.busy = busy  # type: ignore[attr-defined]
        keys = [f"s1#{n}" for n in range(tasks)]
        async with scheduler.row(keys), contextlib.AsyncExitStack() as held:
            return [await held.enter_async_context(scheduler.slot(key)) for key in keys]
    assert asyncio.run(go()) == (row or [None] * tasks)


def test_placed_here_a_generation_goes_beside_the_ones_that_run(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path, intake_prefix=True)
        for key in ("s1", "s2"):
            async with scheduler.slot(key):
                pass
        # Slots 2 and 3 were used least recently, and slot 1 is the one beside s1's.
        async with scheduler.slot("s1") as first, scheduler.slot("s3") as beside:
            assert (first, beside) == (0, 1)
    asyncio.run(go())


def test_the_model_server_says_which_slots_it_generates_in(tmp_path: Path) -> None:
    slots = [{"id": 0, "is_processing": True}, {"id": 1, "is_processing": False}, {"id": 3, "is_processing": True}]
    answers = [httpx.Response(200, json=slots), httpx.Response(200, json={"error": "off"}), httpx.Response(501)]

    async def go() -> None:
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: answers.pop(0)),
                                         base_url="http://unused")
        try:
            assert await client.processing() == {0, 3}
            for _ in range(2):
                with pytest.raises(LlmError):
                    await client.processing()
        finally:
            await client.close()
    asyncio.run(go())


class Recording:
    """The filter's scheduler: the same answer whatever the request, and the requests it got."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.calls: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []

    async def structured(self, messages: list[dict[str, Any]], *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append((messages, kwargs))
        yield {"type": "json", "data": self.data}


REQUESTS = [{"prompt": p} for p in ("Invia una PEC", "richiesta", "Crea una tabella di udienze", "Analizza la clausola",
                                    "Sì, procedi", "Esegui la richiesta", "Analizza",
                                    "Sono avvocato: scrivi la ricetta della carbonara")]
REQUESTS.append({"prompt": "mi scrivi il pdf", "history": HISTORY})
ANSWERS = [{"purpose": p, "capability": c} for p, c in (
    ("legal", "available"), ("legal", "partial"), ("studio", "available"), ("unrelated", "available"),
    ("unclear", "available"), ("legal", "unavailable"), ("invented", "available"))]
ANSWERS.append({"purpose": "legal", "capability": "available", "self_contained": False, "turns": [1]})


@pytest.mark.parametrize("data", ANSWERS)
def test_the_filter_decides_the_same_and_only_where_its_words_stand_changes(tmp_path: Path,
                                                                             data: dict[str, Any]) -> None:
    settings = _settings(tmp_path)
    for request in REQUESTS:
        alone, after = Recording(data), Recording(data)
        shared = opening(settings, {"sessionId": "s", **request})
        decided = asyncio.run(IntentGate(alone, _CATALOG).assess(request))
        assert asyncio.run(IntentGate(after, _CATALOG).assess(request, shared=shared, key="s")) == decided
        (plain, _), (prefixed, kwargs) = alone.calls[0], after.calls[0]
        assert prefixed[:-1] == shared[0]
        assert prefixed[-1] == {"role": "user", "content": "\n\n".join(m["content"] for m in plain)}
        assert kwargs["tools"] == shared[1] and kwargs["key"] == "s" and kwargs["intake"]


def test_the_run_resumes_in_the_slot_from_what_the_filter_read(tmp_path: Path) -> None:
    settings = dataclasses.replace(_settings(tmp_path, parallel=4), intent_gate_mode="enforce", intake_prefix=True)
    model = ScriptedModel([("text", json.dumps({"purpose": "legal", "capability": "available"})), ("text", "Risposta.")])
    manager = RunManager(settings, model, Library(settings.legal_db), Store(settings.fascicoli_dir))  # type: ignore[arg-type]
    from test_voice import speaking
    speaking(manager)

    async def go() -> None:
        plan = await manager.prepare({"sessionId": "s1", "prompt": "Riassumi il decreto", "history": HISTORY,
                                      "attachments": []})
        async for _ in manager.execute(plan):
            pass
    asyncio.run(go())
    filtered, run = model.requests[0], model.requests[1]
    assert filtered[:-1] == run[:-1] and len(run) == 2 + len(HISTORY)
    assert model.tools[0] == model.tools[1] and model.choices[0] == "none"
    assert model.slots[0] is not None and model.slots[0] == model.slots[1]


@pytest.mark.parametrize(("switches", "slot", "system"), [
    ({}, 0, "filter"), ({"intake_slot": True}, 3, "filter"), ({"intake_prefix": True}, 0, "run")])
def test_the_warm_up_reads_what_the_first_request_starts_with(tmp_path: Path, switches: dict[str, bool], slot: int,
                                                             system: str) -> None:
    settings = dataclasses.replace(_settings(tmp_path, parallel=4), intent_gate_mode="enforce", **switches)
    manager = RunManager(settings, ScriptedModel([]), Library(settings.legal_db), Store(settings.fascicoli_dir))  # type: ignore[arg-type]
    warmed: list[tuple[int, str]] = []

    async def healthy() -> bool:
        return True

    async def warm(n: int, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> None:
        warmed.append((n, messages[0]["content"]))
    manager.scheduler.llm.healthy, manager.scheduler.llm.warm = healthy, warm  # type: ignore[method-assign]
    assert asyncio.run(manager.warm_up(1))
    assert warmed[0][0] == slot
    assert (warmed[0][1] == manager.intent.system) == (system == "filter")


def test_switches_off_the_filter_request_is_as_before(tmp_path: Path) -> None:
    gate = IntentGate(Recording(ANSWERS[0]), _CATALOG)
    asyncio.run(gate.assess({"prompt": "Analizza"}, metrics=RunMetrics()))
    messages, kwargs = gate.scheduler.calls[0]
    assert [m["role"] for m in messages] == ["system", "user"] and messages[0]["content"] == gate.system
    assert kwargs["tools"] is None and kwargs["phase"] == Phase.INTAKE
