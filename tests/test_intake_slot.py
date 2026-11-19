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
import dataclasses
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_runs import ScriptedModel, _settings

from paperagent_server.agent.admission import opening
from paperagent_server.agent.capability import _CATALOG
from paperagent_server.agent.runs import RunManager
from paperagent_server.agent.runstate import Phase, RunMetrics
from paperagent_server.agent.scheduler import Scheduler
from paperagent_server.agent.scope import IntentGate
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.llm import LlmClient
from paperagent_server.legal.library import Library

HISTORY = [{"role": "user", "text": "cosa dice il decreto"}, {"role": "assistant", "text": "Il decreto ingiunge."}]


class Placed(ScriptedModel):
    """The scripted model, with the slot each request was placed in."""

    def __init__(self, script: list[tuple[Any, ...]]) -> None:
        super().__init__(script)
        self.slots: list[int | None] = []

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):  # type: ignore[no-untyped-def]
        self.slots.append(slot)
        async for item in super().stream(messages, tools, max_tokens, sampling, schema, tool_choice, slot):
            yield item


def _scheduler(tmp_path: Path, **switches: bool) -> Scheduler:
    return Scheduler(dataclasses.replace(_settings(tmp_path, parallel=4), **switches), Placed([]))  # type: ignore[arg-type]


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
            assert 3 not in {a, b, c}  # the conversations keep off the filter's slot while another is free
            async with scheduler.slot("d") as d:
                assert d == 3  # the last free one is taken, never waited for
        async with scheduler.slot(intake=True) as first, scheduler.slot(intake=True) as second:
            assert first == 3 and second != 3  # the filter's own busy: another, never a wait
        async with scheduler.slot("a") as again:
            assert again == a  # a conversation goes back to its slot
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


class Recording:
    """The filter's scheduler: the same answer whatever the request, and the requests it got."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.calls: list[tuple[list[dict[str, Any]], dict[str, Any]]] = []

    async def structured(self, messages: list[dict[str, Any]], *args: Any, **kwargs: Any):  # type: ignore[no-untyped-def]
        self.calls.append((messages, kwargs))
        yield {"type": "json", "data": self.data}


# The messages and the answers of the filter's existing tests (test_intent_web, test_resolved_request).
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
        assert prefixed[:-1] == shared[0]  # the run's own beginning ...
        assert prefixed[-1] == {"role": "user", "content": "\n\n".join(m["content"] for m in plain)}  # ... same words
        assert kwargs["tools"] == shared[1] and kwargs["key"] == "s" and kwargs["intake"]


def test_the_run_resumes_in_the_slot_from_what_the_filter_read(tmp_path: Path) -> None:
    settings = dataclasses.replace(_settings(tmp_path, parallel=4), intent_gate_mode="enforce", intake_prefix=True)
    model = Placed([("text", json.dumps({"purpose": "legal", "capability": "available"})), ("text", "Risposta.")])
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
    assert filtered[:-1] == run[:-1] and len(run) == 2 + len(HISTORY)  # system and history: one beginning
    assert model.tools[0] == model.tools[1] and model.choices[0] == "none"
    assert model.slots[0] is not None and model.slots[0] == model.slots[1]


@pytest.mark.parametrize(("switches", "slot", "system"), [
    ({}, 0, "filter"), ({"intake_slot": True}, 3, "filter"), ({"intake_prefix": True}, 0, "run")])
def test_the_warm_up_reads_what_the_first_request_starts_with(tmp_path: Path, switches: dict[str, bool], slot: int,
                                                             system: str) -> None:
    settings = dataclasses.replace(_settings(tmp_path, parallel=4), intent_gate_mode="enforce", **switches)
    manager = RunManager(settings, Placed([]), Library(settings.legal_db), Store(settings.fascicoli_dir))  # type: ignore[arg-type]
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
