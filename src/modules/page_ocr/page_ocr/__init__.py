"""One page image to plain text. PP-DocLayoutV3 finds the regions and their reading order, MiniCPM-OCR 1.0 reads each
region through an OpenAI-compatible server (llama-server), and every region is kept: letterhead, page number, footnotes
and the words inside a stamp, because on a legal page any of them can matter.

The package holds no policy. Where the model is served, where the layout model runs and how many pages are read at once
are the caller's settings. Nothing outlives a call: a page's crops and the engine's records live in a folder removed
before `read` returns, and the engine logs warnings only, never a page's words."""
from __future__ import annotations

import html
import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from typing import Any

__all__ = ["Page", "PageReader", "ReadError", "Settings", "plain_text"]

IMAGES = re.compile(r"!\[[^\]]*\]\([^)]*\)")
TABLE = re.compile(r"<table\b[^>]*>(.*?)</table>", re.DOTALL | re.IGNORECASE)
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.DOTALL | re.IGNORECASE)
CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.DOTALL | re.IGNORECASE)
TAG = re.compile(r"<[^>]+>")
HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.MULTILINE)
UPRIGHT = {"model_dir": "PP-LCNet_x1_0_doc_ori", "det_model_dir": "PP-OCRv5_mobile_det",
           "textline_model_dir": "PP-LCNet_x1_0_textline_ori"}


def plain_text(markdown: str) -> str:
    """The engine's Markdown as the words of the page: a table row is one line with its cells between bars, a heading
    loses its marks, a picture link goes and the words read inside a picture stay."""
    def table(match: re.Match[str]) -> str:
        rows = ("| " + " | ".join(re.sub(r"\s+", " ", TAG.sub(" ", cell)).strip() for cell in CELL.findall(row)) + " |"
                for row in ROW.findall(match.group(1)))
        return "\n" + "\n".join(rows) + "\n"

    text = html.unescape(TAG.sub(" ", HEADING.sub("", TABLE.sub(table, IMAGES.sub("", markdown)))))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


@dataclass(frozen=True)
class Settings:
    server_url: str  # the OpenAI-compatible server holding MiniCPM-OCR 1.0, e.g. http://127.0.0.1:8087
    model: str  # the name the server knows it by
    layout_model_dir: Path  # PP-DocLayoutV3_infer
    upright_dir: Path | None = None  # Paddle's three models that turn a rotated page upright; None reads it as given
    device: str = "cpu"  # where the layout model runs: "cpu" or "cuda:0"
    pages_at_once: int = 2  # one layout model each
    regions_at_once: int = 4  # one page's regions in flight at the server
    request_timeout_s: int = 180
    work_dir: Path | None = None  # where a page's crops wait while it is read


@dataclass(frozen=True)
class Page:
    text: str
    regions: int  # what the layout model found on the page
    unread: int  # regions the server did not answer: their words are missing from `text`


class ReadError(RuntimeError):
    """The page was not read at all: the engine failed before any region came back. The message is the engine's own
    error for the page (a layout or server failure), never the page's words."""


def _page_error(run: Path) -> str:
    """The engine's error for a failed page, from the record it writes per page (per_page_metrics.jsonl)."""
    record = run / "per_page_metrics.jsonl"
    rows = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()] if record.exists() else []
    return "; ".join(str(row.get("error") or row.get("status")) for row in rows if row.get("status") != "ok")[:300]


class PageReader:
    """The layout models load once, `pages_at_once` of them, and each `read` holds one, so that many threads may read at
    once. The server connection is shared: the engine keeps one HTTP session per thread."""

    def __init__(self, settings: Settings) -> None:
        from minicpmvocr import create_backend, create_layout_detector  # Paddle loads here, never at import
        from minicpmvocr.pipeline.upright import build_upright_corrector

        self.settings = settings
        with tempfile.TemporaryDirectory(prefix="setup-", dir=settings.work_dir) as folder:
            (Path(folder) / "page.png").touch()  # the engine's settings name a page that exists
            config = self._config(Path(folder))
        self._engine = create_backend(config)
        self._engine.start()
        self._slots: Queue[tuple[Any, Any]] = Queue()
        for _ in range(max(1, settings.pages_at_once)):
            detector = create_layout_detector(config["layout"])
            detector.start()
            self._slots.put((detector, build_upright_corrector(config)))

    def read(self, image: bytes) -> Page:
        from minicpmvocr import pipelined_run

        detector, upright = self._slots.get()
        folder = Path(tempfile.mkdtemp(prefix="page-", dir=self.settings.work_dir))
        try:
            (folder / "page.png").write_bytes(image)
            config = self._config(folder)
            summary = pipelined_run(config, resources={"detectors": [detector], "engine": self._engine,
                                                       "upright": upright})
            counts = summary.get("counts") or {}
            written = list(Path(config["_meta"]["output_dir"]).glob("*.md"))
            if counts.get("failed") or len(written) != 1:
                raise ReadError(_page_error(Path(config["_meta"]["run_dir"])) or f"{len(written)} pages written")
            return Page(plain_text(written[0].read_text(encoding="utf-8")), int(counts.get("blocks") or 0),
                        int(counts.get("failed_blocks") or 0))
        finally:
            shutil.rmtree(folder, ignore_errors=True)
            self._slots.put((detector, upright))

    def _config(self, folder: Path) -> dict[str, Any]:
        """The authors' quick start (`minicpmvocr parse`) with every region kept and the words in pictures read."""
        import minicpmvocr
        from minicpmvocr import load_config

        s = self.settings
        upright: dict[str, Any] = {"enabled": s.upright_dir is not None}
        if s.upright_dir is not None:
            # Named, the CPU makes the SDK build its orientation models without oneDNN: with it, a model read from a
            # thread other than the last raised `std::exception`, and every page runs on a new layout thread.
            upright |= {key: str(s.upright_dir / name) for key, name in UPRIGHT.items()} | {"device": s.device}
        overrides = {
            "run": {"run_root": str(folder), "run_tag": "run", "mode": "oneshot_file"},
            "input": {"file_path": str(folder / "page.png"), "file_paths": [], "manifest": "", "image_dir": "",
                      "files_dir": "", "limit": 0},
            "engine": {"type": "llamacpp", "server_url": "", "server_urls": [s.server_url], "model_name": s.model,
                       "max_model_len": 40960, "startup_timeout_sec": 60, "request_timeout_sec": s.request_timeout_s,
                       "request_ready_timeout_sec": 30},
            "layout": {"enabled": True, "model_dir": str(s.layout_model_dir), "device": s.device,
                       "use_ocr_for_image_block": True},
            "upright": upright,
            "pipeline": {"overlap_layout": True, "max_workers": max(1, s.regions_at_once),
                         "image_document_scope": "file"},
            "markdown": {"ignore_labels": [], "image_render": "placeholder", "image_format": ""},
            "logging": {"level": "WARNING", "progress_log_every": 10**9},
        }
        return load_config(str(Path(minicpmvocr.__file__).parent / "configs" / "minicpmvocr.yaml"), overrides)
