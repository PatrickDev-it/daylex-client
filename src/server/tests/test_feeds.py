"""Runs that outlive their connection (rfc/117): a dropped connection only stops the reading, the app reads on from
the last line it has, Stop ends the run at once, and an app that does not ask for it runs as before."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from daylex_server import app as api
from daylex_server import protocol
from daylex_server.agent.capacity import Capacity
from daylex_server.agent.feeds import Feeds


class Source:
    """A run's lines, written when the test says, and whether the run was stopped."""

    def __init__(self) -> None:
        self.queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.closed = False

    async def lines(self):
        try:
            while (line := await self.queue.get()) is not None:
                yield line
        finally:
            self.closed = True


async def _take(reader, n: int) -> list[bytes]:
    return [await anext(reader) for _ in range(n)]


def test_a_reader_gets_the_lines_after_the_ones_it_has_then_the_live_ones() -> None:
    async def go() -> None:
        feeds, source = Feeds(grace_s=60), Source()
        feed = feeds.start("k", source.lines())
        for line in (b"1\n", b"2\n", b"3\n"):
            source.queue.put_nowait(line)
        first = feeds.read("k", feed)
        assert await _take(first, 2) == [b"1\n", b"2\n"]
        await first.aclose()  # the connection dropped after two lines
        source.queue.put_nowait(b"4\n")
        await asyncio.sleep(0)
        assert not source.closed  # the run goes on without a reader
        again = feeds.read("k", feeds.find("k", feed.run_id), after=2)
        assert await _take(again, 2) == [b"3\n", b"4\n"]
        source.queue.put_nowait(None)
        assert [line async for line in again] == []
        assert feed.ended and source.closed

    asyncio.run(go())


def test_a_run_nobody_reads_is_stopped_after_the_grace_and_an_ended_one_forgotten() -> None:
    async def go() -> None:
        feeds, source = Feeds(grace_s=0.05), Source()
        feed = feeds.start("k", source.lines())
        reader = feeds.read("k", feed)
        source.queue.put_nowait(b"1\n")
        assert await _take(reader, 1) == [b"1\n"]
        await reader.aclose()
        await asyncio.sleep(0.2)
        assert source.closed and feeds.find("k", feed.run_id) is None

        ended = Source()
        feed = feeds.start("k", ended.lines())
        ended.queue.put_nowait(b"done\n")
        ended.queue.put_nowait(None)
        assert [line async for line in feeds.read("k", feed)] == [b"done\n"]
        assert feeds.find("k", feed.run_id) is feed  # kept a while for an app that lost the last line
        await asyncio.sleep(0.2)
        assert feeds.find("k", feed.run_id) is None

    asyncio.run(go())


def test_stop_ends_the_run_at_once_and_only_the_run_named() -> None:
    async def go() -> None:
        feeds, source = Feeds(grace_s=60), Source()
        feed = feeds.start("k", source.lines())
        reader = feeds.read("k", feed)
        waiting = asyncio.ensure_future(anext(reader, None))
        await asyncio.sleep(0)
        assert not await feeds.stop("k", "another-run")
        assert await feeds.stop("k", feed.run_id)
        assert source.closed and await waiting is None
        assert feeds.find("k", feed.run_id) is None
        assert not await feeds.stop("k")

    asyncio.run(go())


class Runs:
    """The run manager as start_run sees it: a run whose events the test writes."""

    def __init__(self) -> None:
        self.events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        self.stopped = False

    async def prepare(self, request: dict[str, Any]) -> object:
        return object()

    async def execute(self, plan: object):
        try:
            while (event := await self.events.get()) is not None:
                yield event
        finally:
            self.stopped = True


def _request(state: SimpleNamespace, path: str, headers: dict[str, str] | None = None) -> Request:
    return Request({"type": "http", "method": "POST", "path": path, "app": SimpleNamespace(state=state),
                    "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]})


def _state() -> SimpleNamespace:
    return SimpleNamespace(runs=Runs(), settings=SimpleNamespace(intent_gate_mode="off"), capacity=Capacity(),
                           feeds=Feeds(grace_s=60))


def test_a_resumable_run_goes_on_past_its_connection_and_is_read_on_from_the_last_line() -> None:
    async def go() -> None:
        state = _state()
        body = protocol.RunRequest(sessionId="s", prompt="Spiega il contratto")
        response = await api.start_run(body, _request(state, protocol.RUNS_PATH, {protocol.RESUME_HEADER: "1"}), "u")
        run_id = response.headers[protocol.RUN_ID_HEADER]
        state.runs.events.put_nowait(protocol.text("Primo"))
        lines = response.body_iterator
        assert json.loads(await anext(lines)) == protocol.text("Primo")
        await lines.aclose()  # the connection dropped
        state.runs.events.put_nowait(protocol.text("Secondo"))
        state.runs.events.put_nowait(protocol.DONE)
        await asyncio.sleep(0)
        assert not state.runs.stopped and state.capacity.holders["u"] == 1
        state.runs.events.put_nowait(None)
        again = await api.run_events("s", _request(state, "/events"), run=run_id, after=1, holder="u")
        assert [json.loads(line) async for line in again.body_iterator] == [protocol.text("Secondo"), protocol.DONE]
        assert state.runs.stopped and not state.capacity.holders
        with pytest.raises(HTTPException) as other:
            await api.run_events("s", _request(state, "/events"), run=run_id, after=0, holder="another")
        assert other.value.status_code == 404

    asyncio.run(go())


def test_stop_and_a_new_run_end_the_run_before_and_give_back_its_capacity() -> None:
    async def go() -> None:
        state = _state()
        body = protocol.RunRequest(sessionId="s", prompt="Spiega il contratto")
        resume = {protocol.RESUME_HEADER: "1"}
        first = await api.start_run(body, _request(state, protocol.RUNS_PATH, resume), "u")
        assert state.capacity.holders["u"] == 1
        stopped = await api.stop_run("s", protocol.RunStopRequest(run=first.headers[protocol.RUN_ID_HEADER]),
                                     _request(state, "/stop"), "u")
        # Stopped before its task ever ran: its capacity is given back all the same.
        assert stopped == {"stopped": True} and not state.capacity.holders

        state.runs = Runs()
        await api.start_run(body, _request(state, protocol.RUNS_PATH, resume), "u")
        await asyncio.sleep(0)  # under way
        previous, state.runs = state.runs, Runs()
        await api.start_run(body, _request(state, protocol.RUNS_PATH, resume), "u")
        assert previous.stopped and state.capacity.holders["u"] == 1

    asyncio.run(go())


def test_without_the_header_a_dropped_connection_stops_the_run_as_before() -> None:
    async def go() -> None:
        state = _state()
        body = protocol.RunRequest(sessionId="s", prompt="Spiega il contratto")
        response = await api.start_run(body, _request(state, protocol.RUNS_PATH), "u")
        assert protocol.RUN_ID_HEADER not in response.headers
        state.runs.events.put_nowait(protocol.text("Primo"))
        lines = response.body_iterator
        await anext(lines)
        await lines.aclose()
        assert state.runs.stopped and not state.capacity.holders

    asyncio.run(go())
