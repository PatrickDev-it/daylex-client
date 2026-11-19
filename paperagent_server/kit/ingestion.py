"""Bounded document extraction; cancellation does not release capacity while a thread still works."""
from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

DOCUMENT_WORKERS = 2
DOCUMENT_QUEUE = 8


class IngestionBusy(RuntimeError):
    """Bounded upload capacity is exhausted; the caller can retry without a server error."""


class IngestionQueue:
    def __init__(self, workers: int = DOCUMENT_WORKERS, capacity: int = DOCUMENT_QUEUE):
        self.pool = ThreadPoolExecutor(workers, thread_name_prefix="documents")
        self.capacity = threading.BoundedSemaphore(capacity)

    async def run(self, function, *args):
        if not self.capacity.acquire(blocking=False):
            raise IngestionBusy("Sono già in lettura diversi documenti. Riprova tra poco.")
        try:
            future = self.pool.submit(function, *args)
        except BaseException:
            self.capacity.release()
            raise
        future.add_done_callback(lambda _: self.capacity.release())
        return await asyncio.wrap_future(future)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
