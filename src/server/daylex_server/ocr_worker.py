"""Private Unix-socket OCR endpoint, with a bounded page queue and WORKERS pages read at once. The engine is
`page_ocr` (rfc/060 §6): the layout model ocr.env names in this process (PP-DocLayoutV4 with its page deformation
correction, rfc/070), MiniCPM-OCR 1.0 on its own llama-server (daylex-ocr-model).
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

from .casefile.ocr import (
    CUT_REGIONS,
    MAX_IMAGE_BYTES,
    NO_REGIONS,
    PAGE_TIMEOUT_S,
    QUEUE_SIZE,
    UNREAD_REGIONS,
    WORKERS,
    OcrResult,
)

Engine = Callable[[bytes], OcrResult]
log = logging.getLogger("daylex.ocr")


def minicpm(env: Mapping[str, str] = os.environ) -> Engine:
    """The engine this unit's environment names (ocr.env): the layout models load once, one per page read at once."""
    from page_ocr import PageReader, ReadError, Settings

    upright = env.get("OCR_UPRIGHT_DIR", "")
    # The layout model's reader and its page deformation correction where ocr.env names them, page_ocr's otherwise.
    layout = ({"layout_provider": env["OCR_LAYOUT_PROVIDER"]} if env.get("OCR_LAYOUT_PROVIDER") else {}) | (
        {"layout_deform": True} if env.get("OCR_LAYOUT_DEFORM") == "1" else {})
    reader = PageReader(Settings(  # by name: page_ocr 0.3.0 put a field among these and moved the rest one place
        server_url=f"http://127.0.0.1:{env['OCR_MODEL_PORT']}", model=env["OCR_MODEL_ALIAS"],
        layout_model_dir=Path(env["OCR_LAYOUT_DIR"]), upright_dir=Path(upright) if upright else None,
        device=env.get("OCR_LAYOUT_DEVICE", "cpu"), pages_at_once=WORKERS,
        regions_at_once=int(env["OCR_MODEL_PARALLEL"]), work_dir=Path(env["RUNTIME_DIRECTORY"]),
        # What the model server gives one request is the context it was started with divided among its slots: the
        # unit and this worker read both from ocr.env (rfc/094).
        context_tokens=int(env["OCR_MODEL_CTX_SIZE"]) // int(env["OCR_MODEL_PARALLEL"]), **layout))

    def engine(image: bytes) -> OcrResult:
        try:
            page = reader.read(image, deadline_s=PAGE_TIMEOUT_S)  # a page's regions share its time (rfc/093)
        except ReadError as error:
            log.warning("page not read: %s", error)  # the engine's error: never the page's words
            return OcrResult(reason="engine_error")
        if page.notes:
            log.warning("page read with notes: %s", ", ".join(page.notes))  # codes: never the page's words
        # A region not answered at all is the larger loss, so it names the page when there are both.
        reason = UNREAD_REGIONS if page.unread else CUT_REGIONS if page.cut else ""
        if not page.text:
            if not page.regions:  # a blank sheet and a layout that failed look alike: neither read nor empty
                return OcrResult(status=NO_REGIONS, reason=NO_REGIONS)
            return OcrResult(status="failed" if reason else "empty", reason=reason)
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
