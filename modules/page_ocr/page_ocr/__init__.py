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
import threading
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
DEFORMING = ("ppdoclayout4_paddlex",)  # the SDK's layout readers that straighten a page: V4 predicts its warp

# The engine writes what a page sets raised or lowered as inline LaTeX: a footnote mark "42.956,56$^{1}$", "1$^{a}$",
# "n$^{\circ}$", "m$^{2}$", "H$_{2}$O". Only a span with a mark (^ _ \) is mathematics: "$5 e $10" are prices.
MATH = re.compile(r"(?<!\\)\$(?!\$)([^$\n]{1,80}?)(?<!\\)\$|\\\((.{1,80}?)\\\)")
WORDS = re.compile(r"\\(?:text|textrm|mathrm|mathbf|mathit|operatorname|rm)\s*\{([^{}]*)\}")
SYMBOLS = {r"\%": "%", r"\S": "§", r"\circ": "°", r"\degree": "°", r"\times": "×", r"\cdot": "·", r"\euro": "€",
           r"\pm": "±", r"\geq": "≥", r"\ge": "≥", r"\leq": "≤", r"\le": "≤", r"\neq": "≠", r"\approx": "≈",
           r"\&": "&", r"\#": "#", r"\_": "_", r"\,": " ", r"\;": " ", r"\:": " ", r"\ ": " ", r"\!": ""}
SYMBOL = re.compile("|".join(re.escape(s) + (r"(?![A-Za-z])" if s[-1].isalpha() else "")  # \S is not \Sigma
                             for s in sorted(SYMBOLS, key=len, reverse=True)))
# Raised: digits and signs as Unicode superscripts, and the Italian ordinal's a and o as the ordinal marks (1ª, 2º).
RAISED = dict(zip("0123456789+-=()ao°", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ªº°"))
LOWERED = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"))
SHIFT = re.compile(r"\s*([\^_])\s*(?:\{([^{}]*)\}|(\S))")


def _math(span: str) -> str | None:
    """An inline LaTeX span as the characters a page shows, or None when any part of it has no such character: the
    span then stays as the engine wrote it, never with a mark dropped (56 with its note 1 must not read 561)."""
    def shift(match: re.Match[str]) -> str:
        table = RAISED if match[1] == "^" else LOWERED
        chars = re.sub(r"\s+", "", match[2] if match[2] is not None else match[3])
        if not chars or any(c not in table for c in chars):
            raise LookupError
        return "".join(table[c] for c in chars)

    text = SYMBOL.sub(lambda m: SYMBOLS[m[0]], WORDS.sub(r"\1", span))
    try:
        text = SHIFT.sub(shift, text)
    except LookupError:
        return None
    return None if re.search(r"[\\{}^_]", text) else re.sub(r"\s+", " ", text).strip()


def _inline_math(text: str) -> str:
    def plain(match: re.Match[str]) -> str:
        span = match[1] if match[1] is not None else match[2]
        return (_math(span) or match[0]) if re.search(r"[\\^_]", span) else match[0]

    return MATH.sub(plain, text)


def plain_text(markdown: str) -> str:
    """The engine's Markdown as the words of the page: a table row is one line with its cells between bars, a heading
    loses its marks, a picture link goes and the words read inside a picture stay, and a raised or lowered mark the
    engine wrote in LaTeX is its Unicode character (`$^{1}$` is ¹)."""
    def table(match: re.Match[str]) -> str:
        rows = ("| " + " | ".join(re.sub(r"\s+", " ", TAG.sub(" ", cell)).strip() for cell in CELL.findall(row)) + " |"
                for row in ROW.findall(match.group(1)))
        return "\n" + "\n".join(rows) + "\n"

    text = html.unescape(TAG.sub(" ", HEADING.sub("", TABLE.sub(table, IMAGES.sub("", _inline_math(markdown))))))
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
    # A new field goes last: a caller may give the ones above by position.
    layout_provider: str = "ppdoclayout3_paddlex"  # the SDK's reader of `layout_model_dir`: ppdoclayout4_paddlex for V4
    layout_deform: bool = False  # V4 straightens a curved or folded page's regions (SDK 1.0.6's use_layout_deform)

    def __post_init__(self) -> None:
        if self.layout_deform and self.layout_provider not in DEFORMING:  # V3 would ignore it and say nothing
            raise ValueError(f"layout_deform needs a layout reader that straightens a page ({', '.join(DEFORMING)}), "
                             f"not {self.layout_provider}")


@dataclass(frozen=True)
class Page:
    text: str
    regions: int  # what the layout model found on the page
    unread: int  # regions the server did not answer: their words are missing from `text`
    cut: int = 0  # regions whose answer the server stopped short (0.4.0): the end of their words is missing


class ReadError(RuntimeError):
    """The page was not read at all: the engine failed before any region came back. The message is the engine's own
    error for the page (a layout or server failure), never the page's words."""


def _page_error(run: Path) -> str:
    """The engine's error for a failed page, from the record it writes per page (per_page_metrics.jsonl)."""
    record = run / "per_page_metrics.jsonl"
    rows = [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()] if record.exists() else []
    return "; ".join(str(row.get("error") or row.get("status")) for row in rows if row.get("status") != "ok")[:300]


class _Counted:
    """The shared engine as one page sees it: every answer passes through unchanged, and the ones the server stopped
    short (`finish_reason` "length": the slot's context or the region's token budget ran out) are counted. The SDK
    keeps such a region `ok` with the words it got, so this count is the only trace of the cut."""

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._lock = threading.Lock()  # one page's regions are in flight at once
        self.cut = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._engine, name)

    def recognize(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        answer = self._engine.recognize(*args, **kwargs)
        if answer.get("finish_reason") == "length":
            with self._lock:
                self.cut += 1
        return answer

    predict_crop = recognize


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
        engine = _Counted(self._engine)
        try:
            (folder / "page.png").write_bytes(image)
            config = self._config(folder)
            summary = pipelined_run(config, resources={"detectors": [detector], "engine": engine, "upright": upright})
            counts = summary.get("counts") or {}
            written = list(Path(config["_meta"]["output_dir"]).glob("*.md"))
            if counts.get("failed") or len(written) != 1:
                raise ReadError(_page_error(Path(config["_meta"]["run_dir"])) or f"{len(written)} pages written")
            return Page(plain_text(written[0].read_text(encoding="utf-8")), int(counts.get("blocks") or 0),
                        int(counts.get("failed_blocks") or 0), engine.cut)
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
            # The SDK's gate skips a page it counts fewer than six lines on, and a sideways page of one table counts
            # two: read sideways, its title and the line under it were lost. A turn still needs the line vote.
            upright["doc_gate"] = False
        overrides = {
            "run": {"run_root": str(folder), "run_tag": "run", "mode": "oneshot_file"},
            "input": {"file_path": str(folder / "page.png"), "file_paths": [], "manifest": "", "image_dir": "",
                      "files_dir": "", "limit": 0},
            "engine": {"type": "llamacpp", "server_url": "", "server_urls": [s.server_url], "model_name": s.model,
                       "max_model_len": 40960, "startup_timeout_sec": 60, "request_timeout_sec": s.request_timeout_s,
                       "request_ready_timeout_sec": 30},
            "layout": {"enabled": True, "provider": s.layout_provider, "model_dir": str(s.layout_model_dir),
                       "device": s.device, "use_ocr_for_image_block": True}
            | ({"use_layout_deform": True} if s.layout_deform else {}),  # named only when asked: 1.0.5 has no such key
            "upright": upright,
            "pipeline": {"overlap_layout": True, "max_workers": max(1, s.regions_at_once),
                         "image_document_scope": "file"},
            "markdown": {"ignore_labels": [], "image_render": "placeholder", "image_format": ""},
            "logging": {"level": "WARNING", "progress_log_every": 10**9},
        }
        return load_config(str(Path(minicpmvocr.__file__).parent / "configs" / "minicpmvocr.yaml"), overrides)
