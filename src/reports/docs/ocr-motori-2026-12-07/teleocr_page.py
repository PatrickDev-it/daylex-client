"""TeleOCR as a page service for `evals.fidelity read --engine http`: POST /page with an image as body, {"markdown": ...}
back. The page goes TeleOCR's own way for an image, as its infer.py takes one (read_fn: the image as a PDF page, then
do_parse with the in-process vLLM engine: layout by the model, then each block), one page at a time.

    TELEOCR_MODEL=dir [TELEOCR_LAYOUT=Detection|Segmentation] [TELEOCR_GPU=0.35] [TELEOCR_LEN=16384] \
        teleenv/bin/python -m uvicorn teleocr_page:app --port 18496
"""
import os
import shutil
import tempfile
import threading
from pathlib import Path

import TeleOCR.config as CONFIG

CONFIG.model_path = os.environ["TELEOCR_MODEL"]
CONFIG.BACKEND = "vllm-engine"
CONFIG.LAYOUT_MODE = os.environ.get("TELEOCR_LAYOUT", "Detection")
CONFIG.GPU_MEMORY_UTILIZATION = float(os.environ.get("TELEOCR_GPU", "0.35"))
CONFIG.MAX_MODEL_LEN = int(os.environ.get("TELEOCR_LEN", CONFIG.MAX_MODEL_LEN))

from fastapi import FastAPI, Request  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from TeleOCR.engine import do_parse  # noqa: E402
from TeleOCR.tools.read_file import images_bytes_to_pdf_bytes  # noqa: E402

app = FastAPI()
lock = threading.Lock()


def markdown(image: bytes) -> str:
    with lock:
        folder = Path(tempfile.mkdtemp(prefix="teleocr-"))
        try:
            do_parse(str(folder), ["page"], [images_bytes_to_pdf_bytes(image)], valid_page_ids=[None])
            return (folder / "page" / "page.md").read_text(encoding="utf-8")
        finally:
            shutil.rmtree(folder, ignore_errors=True)


@app.on_event("startup")
def warm() -> None:
    import io

    from PIL import Image, ImageDraw
    page = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(page).text((100, 100), "Pagina di prova", fill="black")
    buffer = io.BytesIO()
    page.save(buffer, "PNG")
    markdown(buffer.getvalue())


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "layout": CONFIG.LAYOUT_MODE}


@app.post("/page")
async def page(request: Request) -> dict:
    return {"markdown": await run_in_threadpool(markdown, await request.body())}
