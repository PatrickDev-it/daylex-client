"""Private Unix-socket OCR endpoint, with a bounded page queue and two engine processes."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from functools import partial

from fastapi import FastAPI, HTTPException, Request

from .casefile.ocr import MAX_IMAGE_BYTES, PAGE_TIMEOUT_S, QUEUE_SIZE, WORKERS, recognize


def create_app(engine=recognize) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        queue = asyncio.Queue(QUEUE_SIZE)
        app.state.queue = queue
        app.state.pending = 0

        async def worker():
            while True:
                image, future = await queue.get()
                try:
                    if not future.cancelled():
                        result = await asyncio.to_thread(partial(engine, image))
                        if not future.done():
                            future.set_result(result.wire())
                except Exception:  # noqa: BLE001 - one failed image must not terminate the worker
                    if not future.done():
                        future.set_result({"status": "failed", "reason": "worker_error"})
                finally:
                    app.state.pending -= 1
                    queue.task_done()
        workers = [asyncio.create_task(worker()) for _ in range(WORKERS)]
        try:
            yield
        finally:
            for task in workers:
                task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.get("/health")
    async def health():
        return {"ok": True, "queued": app.state.queue.qsize(), "pending": app.state.pending, "workers": WORKERS}

    @app.post("/page")
    async def page(request: Request):
        if app.state.pending >= QUEUE_SIZE:
            raise HTTPException(429, "OCR queue full", headers={"Retry-After": "2"})
        app.state.pending += 1
        submitted = False
        try:
            body = bytearray()
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    body.extend(chunk)
                    if len(body) > MAX_IMAGE_BYTES:
                        raise HTTPException(413, "Page image too large")
            if not body:
                raise HTTPException(400, "Empty page image")
            future = asyncio.get_running_loop().create_future()
            app.state.queue.put_nowait((bytes(body), future))
            submitted = True
            # Includes queue time. A request that times out is not reported as an empty page.
            async with asyncio.timeout(PAGE_TIMEOUT_S):
                return await future
        except TimeoutError as error:
            raise HTTPException(504, "OCR deadline exceeded") from error
        finally:
            if not submitted:
                app.state.pending -= 1
    return app


app = create_app()
