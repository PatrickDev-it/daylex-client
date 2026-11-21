"""Bounded document extraction; cancellation does not release capacity while a thread still works."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

DOCUMENT_WORKERS = 2
DOCUMENT_QUEUE = 8
# Readings waiting for a place: one lawyer's many files wait their turn; past this many, the caller retries.
DOCUMENT_WAITING = 512
WAIT_POLL_S = 0.25


class IngestionBusy(RuntimeError):
    """Bounded upload capacity is exhausted; the caller can retry without a server error."""


class IngestionQueue:
    """The same queue for every caller, never a quota of one: a reading waits for a place, and is refused only past
    DOCUMENT_WAITING readings already waiting."""

    def __init__(self, workers: int = DOCUMENT_WORKERS, capacity: int = DOCUMENT_QUEUE,
                 waiting: int = DOCUMENT_WAITING):
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="documents")
        self.capacity = threading.BoundedSemaphore(capacity)
        self.room = waiting
        self.waiting = 0

    async def _place(self) -> None:
        if self.capacity.acquire(blocking=False):
            return
        if self.waiting >= self.room:
            raise IngestionBusy("Sono già in lettura moltissimi documenti. Riprova tra poco.")
        self.waiting += 1
        try:
            while not self.capacity.acquire(blocking=False):
                await asyncio.sleep(WAIT_POLL_S)
        finally:
            self.waiting -= 1

    async def run(self, function, *args):
        await self._place()
        try:
            future = self.pool.submit(function, *args)
        except BaseException:
            self.capacity.release()
            raise
        future.add_done_callback(lambda _: self.capacity.release())
        return await asyncio.wrap_future(future)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
