"""Runs that outlive their connection (rfc/117).

A run the app asked to resume (`X-Run-Resume: 1`) is pumped by a task of its own into a feed: every NDJSON line it
writes is kept in order, and whoever reads the feed gets the lines from the n-th on, then the live ones. A dropped
connection only stops the reading: the run goes on, and the app asks for the lines after the last it parsed. A feed
nobody reads is stopped after GRACE_S, as a run whose app went away for good; an ended one is kept as long, so the
last lines still reach an app that lost them. Stop, a new run on the same conversation, or the server's shutdown stop
it at once.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from dataclasses import dataclass, field

from ..protocol import RESUME_GRACE_S as GRACE_S


@dataclass(eq=False)
class Feed:
    run_id: str
    lines: list[bytes] = field(default_factory=list)
    ended: bool = False
    readers: int = 0
    task: asyncio.Task[None] | None = None
    # Set and replaced at every new line or at the end: a reader waits on the one it took before reading.
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    timer: asyncio.TimerHandle | None = None
    # What the run holds outside its lines (its capacity): let go when it ends, even if it was stopped before its
    # task ever ran, when the lines' own `finally` never runs.
    release: Callable[[], None] = lambda: None

    def _changed(self) -> None:
        wake, self.wake = self.wake, asyncio.Event()
        wake.set()


class Feeds:
    """The resumable runs under way, one per conversation (its scoped session id)."""

    def __init__(self, grace_s: float = GRACE_S) -> None:
        self.grace_s = grace_s
        self._feeds: dict[str, Feed] = {}
        self._ending: set[asyncio.Task[None]] = set()  # held, so a stop the grace began is never collected half-way

    def start(self, key: str, lines: AsyncIterator[bytes], release: Callable[[], None] = lambda: None) -> Feed:
        """Pumps `lines` into a new feed under `key`, in a task of its own, and calls `release` (idempotent) when the
        run ends. The caller has stopped the one before."""
        feed = Feed(uuid.uuid4().hex[:16], release=release)
        self._feeds[key] = feed
        feed.task = asyncio.create_task(self._pump(key, feed, lines))
        self._idle(key, feed)  # read at once by the response that started it, or stopped after the grace
        return feed

    def find(self, key: str, run_id: str) -> Feed | None:
        feed = self._feeds.get(key)
        return feed if feed is not None and feed.run_id == run_id else None

    async def stop(self, key: str, run_id: str | None = None) -> bool:
        """Stops the run under `key` (only `run_id`, when given) and waits until it has let go of what it held."""
        feed = self._feeds.get(key)
        if feed is None or (run_id is not None and feed.run_id != run_id):
            return False
        await self._end(key, feed)
        return True

    async def read(self, key: str, feed: Feed, after: int = 0) -> AsyncIterator[bytes]:
        """The feed's lines after the first `after`, then each new one, until the run ends or the reader goes."""
        feed.readers += 1
        if feed.timer is not None:
            feed.timer.cancel()
            feed.timer = None
        at = max(0, after)
        try:
            while True:
                wake = feed.wake
                while at < len(feed.lines):
                    at += 1
                    yield feed.lines[at - 1]
                if feed.ended:
                    return
                await wake.wait()
        finally:
            feed.readers -= 1
            if not feed.readers:
                self._idle(key, feed)

    async def close(self) -> None:
        """Stops every run: the server is shutting down."""
        await asyncio.gather(*(self._end(key, feed) for key, feed in list(self._feeds.items())))

    async def _pump(self, key: str, feed: Feed, lines: AsyncIterator[bytes]) -> None:
        try:
            async with aclosing(lines) as source:
                async for line in source:
                    feed.lines.append(line)
                    feed._changed()
        finally:
            feed.release()
            feed.ended = True
            feed._changed()
            if not feed.readers:
                self._idle(key, feed)

    def _idle(self, key: str, feed: Feed) -> None:
        """Nobody reads `feed`: in GRACE_S it is stopped, or forgotten if it has ended."""
        if feed.timer is not None:
            feed.timer.cancel()
        feed.timer = asyncio.get_running_loop().call_later(self.grace_s, self._lapse, key, feed)

    def _lapse(self, key: str, feed: Feed) -> None:
        feed.timer = None
        task = asyncio.create_task(self._end(key, feed))
        self._ending.add(task)
        task.add_done_callback(self._ending.discard)

    async def _end(self, key: str, feed: Feed) -> None:
        if feed.timer is not None:
            feed.timer.cancel()
            feed.timer = None
        if self._feeds.get(key) is feed:
            del self._feeds[key]
        if feed.task is not None and not feed.task.done():
            feed.task.cancel()
            await asyncio.gather(feed.task, return_exceptions=True)
        feed.release()
        feed.ended = True
        feed._changed()
