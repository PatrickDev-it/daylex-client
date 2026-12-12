"""Where each generation is placed (rfc/116), and the intake filter without a wasted read (rfc/046 B2: INTAKE_SLOT,
INTAKE_PREFIX).

llama.cpp at the deployed commit (7fe450e) reads `id_slot` from the request body, and holds a request for a busy
slot until that slot frees (server-context.cpp, get_available_slot and the "requested slot is unavailable, defer
task" branch): so the API places every generation itself, in a slot it knows is free, and never asks for one blindly.
The filter runs before every run, serially (measured 2026-11-12): (a) it has a slot of its own, where its fixed
prompt stays read; (b) it starts as the run's first request and in the slot the run will use, so the run resumes
from what the filter read. The filter decides on the same words either way: only where they stand in the request
changes, and the tests below show it.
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
from daylex_server.agent.scheduler import HOME_S, Scheduler
from daylex_server.agent.scope import IntentGate
from daylex_server.casefile.fascicolo import Store
from daylex_server.kit.llm import LlmClient, LlmError
from daylex_server.legal.library import Library

HISTORY = [{"role": "user", "text": "cosa dice il decreto"}, {"role": "assistant", "text": "Il decreto ingiunge."}]


def _scheduler(tmp_path: Path, **switches: bool) -> Scheduler:
    return Scheduler(dataclasses.replace(_settings(tmp_path, parallel=4), **switches), ScriptedModel([]))  # type: ignore[arg-type]


def test_two_conversations_that_write_in_turn_are_neighbours_when_they_overlap(tmp_path: Path) -> None:
    """rfc/116: llama-server decodes in one pass only slots whose numbers follow one another. Two users write one
    after the other far more often than at once, so the second is placed beside the first while nothing runs."""
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        async with scheduler.slot("s1") as first:
            pass
        async with scheduler.slot("s2") as second:
            pass
        assert (first, second) == (0, 1)
        # Each finds the slot that holds its prompt, whoever starts first, and what nobody names goes beside them.
        async with scheduler.slot("s2") as second, scheduler.slot("s1") as first, scheduler.slot() as query:
            assert (first, second, query) == (0, 1, 2)
        assert scheduler.llm.aside == []  # type: ignore[attr-defined]
    asyncio.run(go())


@pytest.mark.parametrize(("busy", "slots"), [
    (set(), [0, 1, 2, 3]), ({1}, [0, 2]), ({2}, [1, 0]), ({0, 3}, [1, 2]), ({3}, [2, 1, 0]), ({0, 1, 2, 3}, [0])])
def test_generations_at_once_stay_in_one_row_with_what_the_model_server_generates(tmp_path: Path, busy: set[int],
                                                                                  slots: list[int]) -> None:
    """`busy` is another client of the model server (a bench, a probe): its slots are never asked for while another
    is free, and the generations placed here go beside them."""
    async def go() -> list[int]:
        scheduler = _scheduler(tmp_path)
        scheduler.llm.busy = busy  # type: ignore[attr-defined]
        async with contextlib.AsyncExitStack() as held:
            return [await held.enter_async_context(scheduler.slot(f"s1#{n}")) for n in range(len(slots))]
    assert asyncio.run(go()) == slots


def test_when_the_model_server_does_not_say_what_was_placed_here_counts(tmp_path: Path) -> None:
    async def silent() -> set[int]:
        raise LlmError("slots off")

    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        scheduler.llm.processing = silent  # type: ignore[method-assign]
        async with scheduler.slot("s1") as first, scheduler.slot("s2") as second, scheduler.slot("s3") as third:
            assert (first, second, third) == (0, 1, 2)
    asyncio.run(go())


def test_a_slot_is_kept_for_its_conversation_while_it_is_likely_to_write_again(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        for key in "abcd":
            async with scheduler.slot(key):
                pass
        # Every slot holds the prompt of a conversation that just wrote: the fifth takes the one left the longest ago.
        async with scheduler.slot("e") as fifth:
            assert fifth == 0
        # The conversation in slot 2 stopped writing: its slot goes before those of the ones that still write.
        scheduler._idle[2] -= 2 * HOME_S
        async with scheduler.slot("f") as sixth:
            assert sixth == 2
        assert scheduler.llm.aside == []  # type: ignore[attr-defined]
    asyncio.run(go())


def test_a_conversation_that_leaves_its_slot_sends_its_prompt_to_ram(tmp_path: Path) -> None:
    """rfc/116: a prompt left in an idle slot is read again from its first token when asked elsewhere; sent to
    llama-server's RAM cache by a one-token request in that slot, it is loaded in under a second."""
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        for key in "abc":
            async with scheduler.slot(key):
                pass
        # Slot 2 holds c's prompt, and beside a's the only free row is slot 1: c moves, and its prompt with it.
        async with scheduler.slot("a") as a, scheduler.slot("c") as c:
            assert (a, c) == (0, 1) and scheduler.llm.aside == [2]  # type: ignore[attr-defined]
            # b's prompt was in slot 1: llama-server saved it when c's was placed there.
            async with scheduler.slot("b") as b:
                assert b == 2
        async with scheduler.slot("c") as c, scheduler.slot("a") as a, scheduler.slot("b") as b:
            assert (a, c, b) == (0, 1, 2)
        # A slot another client generates in is left as it is: a request there would wait for it.
        scheduler.llm.busy = {1}  # type: ignore[attr-defined]
        async with scheduler.slot("c") as c:
            assert c == 2
        assert scheduler.llm.aside == [2]  # type: ignore[attr-defined]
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
            await client.set_aside(1)
        finally:
            await client.close()
    asyncio.run(go())
    assert sent[0]["id_slot"] == 2 and "id_slot" not in sent[1]
    # What sends a slot's prompt to RAM is one token of another prompt, placed there.
    assert (sent[2]["id_slot"], sent[2]["max_tokens"], sent[2]["cache_prompt"]) == (1, 1, True)


def test_a_generation_goes_beside_the_ones_that_run_before_any_other_rule(tmp_path: Path) -> None:
    async def go() -> None:
        scheduler = _scheduler(tmp_path)
        for key in ("s1", "s2"):
            async with scheduler.slot(key):
                pass
        # Slots 2 and 3 hold nobody's prompt, but only slot 1 is beside s1's: two rows would halve both.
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
