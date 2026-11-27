"""Private Unix-socket OCR endpoint, with a bounded page queue and WORKERS pages read at once. The engine is
`page_ocr` (rfc/060 §6): PP-DocLayoutV3 in this process, MiniCPM-OCR 1.0 on its own llama-server (daylex-ocr-model).
Paddle loads here, in this unit's environment, and never in the API's."""
from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable, Mapping
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request

from .casefile.ocr import MAX_IMAGE_BYTES, PAGE_TIMEOUT_S, QUEUE_SIZE, UNREAD_REGIONS, WORKERS, OcrResult

Engine = Callable[[bytes], OcrResult]
log = logging.getLogger("daylex.ocr")


def minicpm(env: Mapping[str, str] = os.environ) -> Engine:
    """The engine this unit's environment names (ocr.env): the layout models load once, one per page read at once."""
    from page_ocr import PageReader, ReadError, Settings

    upright = env.get("OCR_UPRIGHT_DIR", "")
    reader = PageReader(Settings(
        f"http://127.0.0.1:{env['OCR_MODEL_PORT']}", env["OCR_MODEL_ALIAS"], Path(env["OCR_LAYOUT_DIR"]),
        Path(upright) if upright else None, env.get("OCR_LAYOUT_DEVICE", "cpu"), WORKERS,
        int(env["OCR_MODEL_PARALLEL"]), PAGE_TIMEOUT_S, Path(env["RUNTIME_DIRECTORY"])))

    def engine(image: bytes) -> OcrResult:
        try:
            page = reader.read(image)
        except ReadError as error:
            log.warning("page not read: %s", error)  # the engine's error: never the page's words
            return OcrResult(reason="engine_error")
        reason = UNREAD_REGIONS if page.unread else ""
        if not page.text:
            return OcrResult(status="failed" if page.unread else "empty", reason=reason)
        return OcrResult(page.text, "read", None, len(page.text.split()), reason)
    return engine


def create_app(engine: Engine | None = None, make_engine: Callable[[], Engine] = minicpm) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app):
        queue = asyncio.Queue(QUEUE_SIZE)
        app.state.queue = queue
        app.state.pending = 0
        read = engine or await asyncio.to_thread(make_engine)  # a model server not up in time stops the unit

        async def worker():
            while True:
                image, future = await queue.get()
                try:
                    if not future.cancelled():
                        result = await asyncio.to_thread(partial(read, image))
                        if not future.done():
                            future.set_result(result.wire())
                except Exception:  # noqa: BLE001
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
            async with asyncio.timeout(PAGE_TIMEOUT_S):
                return await future
        except TimeoutError as error:
            raise HTTPException(504, "OCR deadline exceeded") from error
        finally:
            if not submitted:
                app.state.pending -= 1
    return app


app = create_app()
