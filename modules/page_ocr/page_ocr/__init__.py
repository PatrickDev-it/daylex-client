"""One page image to plain text. PP-DocLayoutV3 finds the regions and their reading order, MiniCPM-OCR 1.0 reads each
region through an OpenAI-compatible server (llama-server), and every region is kept: letterhead, page number, footnotes
and the words inside a stamp, because on a legal page any of them can matter.

The package holds no policy. Where the model is served, how much context it gives one request, where the layout model
runs, how many pages are read at once and how long a page may take are the caller's. Nothing outlives a call: a page's
crops and the engine's records live in a folder removed before `read` returns, and the engine logs warnings only, never
a page's words."""
from __future__ import annotations

import copy
import html
import json
import math
import re
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from queue import Queue
from typing import Any, Self

__all__ = ["Page", "PageReader", "ReadError", "Settings", "plain_text"]

IMAGES = re.compile(r"!\[[^\]]*\]\([^)]*\)")
TABLE = re.compile(r"<table\b[^>]*>(.*?)</table>", re.DOTALL | re.IGNORECASE)
ROW = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.DOTALL | re.IGNORECASE)
CELL = re.compile(r"<t[dh]\b([^>]*)>(.*?)</t[dh]>", re.DOTALL | re.IGNORECASE)
SPAN = re.compile(r"""\b(colspan|rowspan)\s*=\s*["']?(\d+)""", re.IGNORECASE)
# The HTML the engine writes: a table with its rows and cells, and the marks a line can carry. Any other text between
# angle brackets is the page's own (`<studio@pec.example>`, "importi < 5.000 €") and stays. A tag is on one line.
TAG = re.compile(r"</?(?:b|i|u|em|strong|sup|sub|br|p|div|span|table|thead|tbody|tr|td|th)(?=[\s/>])[^<>\n]*>",
                 re.IGNORECASE)
HEADING = re.compile(r"^[ \t]*#{1,6}[ \t]+", re.MULTILINE)
MAX_SPAN = 50  # columns or rows one cell merges: a merged cell of a real table is a handful
MAX_GRID = 10_000  # cells all the merges of one table may cover: a table merging more is read without them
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
HTML_MARK = re.compile(r"<(sup|sub)\b[^<>\n]*>([^<>\n]{1,80}?)</\1\s*>", re.IGNORECASE)


def _shifted(mark: str, chars: str) -> str:
    """`chars` as the Unicode characters a page shows raised (`^`) or lowered (`_`); LookupError when any has none."""
    table = RAISED if mark == "^" else LOWERED
    chars = re.sub(r"\s+", "", chars)
    if not chars or any(c not in table for c in chars):
        raise LookupError
    return "".join(table[c] for c in chars)


def _math(span: str) -> str | None:
    """An inline LaTeX span as the characters a page shows, or None when any part of it has no such character: the
    span then stays as the engine wrote it, never with a mark dropped (56 with its note 1 must not read 561)."""
    def shift(match: re.Match[str]) -> str:
        return _shifted(match[1], match[2] if match[2] is not None else match[3])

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


def _html_marks(text: str) -> str:
    """`<sup>1</sup>` and `<sub>2</sub>` as the same characters `$^{1}$` and `$_{2}$` are. A mark with no such character
    is left to the tag removal, which keeps its words apart from the figure before it."""
    def mark(match: re.Match[str]) -> str:
        try:
            return _shifted("^" if match[1].lower() == "sup" else "_", match[2])
        except LookupError:
            return match[0]

    return HTML_MARK.sub(mark, text)


def _grid(rows: list[list[tuple[int, int, str]]]) -> list[list[str]]:
    """A table's rows of `(columns, rows, text)` cells in the columns the page shows them in. A cell that merges columns
    or rows keeps its text at its first place and leaves the others it covers empty: every value stays under its header,
    and no word is on the text twice. A table whose merges cover more than MAX_GRID cells is read without them."""
    rows = [[(columns, min(span, len(rows) - n), text) for columns, span, text in row] for n, row in enumerate(rows)]
    if sum(columns * span for row in rows for columns, span, _ in row) > MAX_GRID:
        rows = [[(1, 1, text) for _, _, text in row] for row in rows]
    placed: list[dict[int, str]] = [{} for _ in rows]
    for n, row in enumerate(rows):
        column = 0
        for columns, span, text in row:
            while column in placed[n]:  # a cell merged down from a row above
                column += 1
            for below in range(span):
                for beside in range(columns):
                    placed[n + below].setdefault(column + beside, "")
            placed[n][column] = text
            column += columns
    return [[cells.get(c, "") for c in range(max(cells, default=-1) + 1)] for cells in placed]


def plain_text(markdown: str) -> str:
    """The engine's Markdown as the words of the page: a table row is one line with its cells between bars (a merged
    cell leaves the columns it covers empty), a heading loses its marks, a picture link goes and the words read inside
    a picture stay, and a raised or lowered mark the engine wrote in LaTeX or as `<sup>` is its Unicode character
    (`$^{1}$` is ¹). The HTML the engine writes goes; any other text between angle brackets stays."""
    def cell(attributes: str, inner: str) -> tuple[int, int, str]:
        span = {name.lower(): min(max(int(number), 1), MAX_SPAN) for name, number in SPAN.findall(attributes)}
        return span.get("colspan", 1), span.get("rowspan", 1), re.sub(r"\s+", " ", TAG.sub(" ", inner)).strip()

    def table(match: re.Match[str]) -> str:
        grid = _grid([[cell(*found) for found in CELL.findall(row)] for row in ROW.findall(match.group(1))])
        return "\n" + "\n".join("| " + " | ".join(cells) + " |" for cells in grid) + "\n"

    text = _html_marks(_inline_math(markdown))
    text = html.unescape(TAG.sub(" ", HEADING.sub("", TABLE.sub(table, IMAGES.sub("", text)))))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _positive(value: object, *, whole: bool) -> bool:
    """Whether `value` is a number above zero, a whole one when `whole`: a bool is not one, nor are infinity and NaN."""
    return isinstance(value, int if whole else (int, float)) and not isinstance(value, bool) and 0 < value < math.inf


@dataclass(frozen=True)
class Settings:
    server_url: str  # the OpenAI-compatible server holding MiniCPM-OCR 1.0, e.g. http://127.0.0.1:8087
    model: str  # the name the server knows it by
    layout_model_dir: Path  # PP-DocLayoutV3_infer
    upright_dir: Path | None = None  # Paddle's three models that turn a rotated page upright; None reads it as given
    device: str = "cpu"  # where the layout model runs: "cpu" or "cuda:0"
    pages_at_once: int = 2  # one layout model each
    regions_at_once: int = 4  # one page's regions in flight at the server
    request_timeout_s: int = 180  # the longest one region's request waits for the server (the page's is `read`'s)
    work_dir: Path | None = None  # where a page's crops wait while it is read
    # A new field goes last: a caller may give the ones above by position.
    layout_provider: str = "ppdoclayout3_paddlex"  # the SDK's reader of `layout_model_dir`: ppdoclayout4_paddlex for V4
    layout_deform: bool = False  # V4 straightens a curved or folded page's regions (SDK 1.0.6's use_layout_deform)
    startup_timeout_s: int = 60  # how long the server may take to answer its health check when the reader is made
    request_ready_timeout_s: int = 30  # how long a region's request is tried again while the server answers nothing
    # What the server gives one request, prompt and answer together: its slot, not its whole context. The SDK caps a
    # region's answer by it, and nothing else of the engine's is told it. Named, so no caller gives it by position.
    context_tokens: int = field(kw_only=True)

    def __post_init__(self) -> None:
        if self.layout_deform and self.layout_provider not in DEFORMING:  # V3 would ignore it and say nothing
            raise ValueError(f"layout_deform needs a layout reader that straightens a page ({', '.join(DEFORMING)}), "
                             f"not {self.layout_provider}")
        for name in ("pages_at_once", "regions_at_once", "context_tokens"):
            if not _positive(getattr(self, name), whole=True):
                raise ValueError(f"{name} must be a whole number of at least 1, not {getattr(self, name)!r}")
        for name in ("request_timeout_s", "startup_timeout_s", "request_ready_timeout_s"):
            if not _positive(getattr(self, name), whole=False):
                raise ValueError(f"{name} must be a positive number of seconds, not {getattr(self, name)!r}")


@dataclass(frozen=True)
class Page:
    """What was read of one page. `regions` 0 is a page the layout model found no region on: a blank sheet and a layout
    failure look alike, so the caller decides what it is. `notes` say what happened to the page besides its words, as
    codes: "deadline" (regions left unread because the page's time ran out) and "cleanup_failed" (its folder was not
    entirely removed)."""

    text: str
    regions: int  # what the layout model found on the page
    unread: int  # regions the server did not answer: their words are missing from `text`
    cut: int = 0  # regions whose answer the server stopped short (0.4.0): the end of their words is missing
    notes: tuple[str, ...] = ()


class ReadError(RuntimeError):
    """The page was not read at all: the engine failed before any region came back. The message is the engine's own
    error for the page (a layout or server failure), never the page's words."""


def _records(run: Path) -> list[dict[str, Any]]:
    """What the engine records of each page it was given (per_page_metrics.jsonl)."""
    record = run / "per_page_metrics.jsonl"
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()] if record.exists() else []


def _page_error(run: Path) -> str:
    """The engine's error for a failed page, from its record."""
    return "; ".join(str(row.get("error") or row.get("status")) for row in _records(run) if row.get("status") != "ok")[:300]


class _Requests:
    """One page's requests to the model server, watched where the engine speaks to it, its dialect, so that no SDK
    method goes by unseen: a request is not built once the page's deadline has passed, and every answer is read for
    the `finish_reason` the server gave. "length" is an answer the server stopped short (the slot's context or the
    region's token budget ran out): the SDK keeps such a region `ok` with the words it got, so this count is the only
    trace of the cut."""

    def __init__(self, deadline: float | None) -> None:
        self.deadline = deadline  # on time.monotonic's clock; None: no limit
        self.answers = self.cut = self.expired = 0
        self._lock = threading.Lock()  # one page's regions are in flight at once

    def left(self) -> float | None:
        return None if self.deadline is None else self.deadline - time.monotonic()

    def ran_out(self, unread: int) -> bool:
        """Whether the page's time is why regions are unread: a request was refused for it, or one that failed was
        waiting when it ended (the last request has no other to be refused after it)."""
        left = self.left()
        return bool(self.expired or (unread and left is not None and left <= 0))

    def engine(self, shared: Any) -> Any:
        """The shared engine as this page's regions use it: its own settings and dialect, the connection shared."""
        view = copy.copy(shared)
        view.engine_cfg = _Budget(shared.engine_cfg, self)
        view.dialect = replace(shared.dialect, build_payload=self._build(shared.dialect.build_payload),
                               parse_response=self._parse(shared.dialect.parse_response))
        return view

    def _build(self, build: Callable[..., Any]) -> Callable[..., Any]:
        def checked(*args: Any) -> Any:
            if (left := self.left()) is not None and left <= 0:
                with self._lock:
                    self.expired += 1
                raise TimeoutError("the page's deadline has passed")  # the SDK counts the region failed
            return build(*args)

        return checked

    def _parse(self, parse: Callable[[Any], Any]) -> Callable[[Any], Any]:
        def counted(body: Any) -> Any:
            choices = body.get("choices") if isinstance(body, dict) else None
            with self._lock:
                self.answers += 1
                self.cut += any(isinstance(c, dict) and c.get("finish_reason") == "length" for c in choices or ())
            return parse(body)

        return counted


class _Budget(dict):
    """The engine's settings as one page's requests read them: a request waits for the server no longer than what is
    left of the page's deadline, and never longer than the settings give one region."""

    BOUNDED = ("request_timeout_sec", "request_ready_timeout_sec")

    def __init__(self, settings: dict[str, Any], requests: _Requests) -> None:
        super().__init__(settings)
        self._requests = requests

    def __getitem__(self, key: str) -> Any:
        value = super().__getitem__(key)
        left = self._requests.left()
        # Never zero: the HTTP library refuses it, and a request built after the deadline never gets that far.
        return min(value, max(left, 0.001)) if key in self.BOUNDED and left is not None else value

    def get(self, key: str, default: Any = None) -> Any:  # dict's own `get` does not go through `__getitem__`
        try:
            return self[key]
        except KeyError:
            return default


class PageReader:
    """The layout models load once, `pages_at_once` of them, and each `read` holds one, so that many threads may read at
    once. The server connection is shared: the engine keeps one HTTP session per thread. `close()`, or leaving a `with`
    block, releases the models."""

    def __init__(self, settings: Settings) -> None:
        from minicpmvocr import create_backend, create_layout_detector  # Paddle loads here, never at import
        from minicpmvocr.pipeline.upright import build_upright_corrector

        self.settings = settings
        with tempfile.TemporaryDirectory(prefix="setup-", dir=settings.work_dir) as folder:
            (Path(folder) / "page.png").touch()  # the engine's settings name a page that exists
            config = self._config(Path(folder))
        self._engine = create_backend(config)
        self._engine.start()
        self._slots: Queue[tuple[Any, Any] | None] = Queue()  # None: the reader is closed
        for _ in range(settings.pages_at_once):
            detector = create_layout_detector(config["layout"])
            detector.start()
            self._slots.put((detector, build_upright_corrector(config)))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *error: object) -> None:
        self.close()

    def close(self) -> None:
        """Waits for the pages being read, then stops the layout models, lets go of them and closes the server
        connection. A closed reader reads no more (`read` raises RuntimeError); closing it again does nothing."""
        held = [self._slots.get() for _ in range(self.settings.pages_at_once)]  # a read gives its slot back when done
        for _ in held:  # first, so that a stop that fails still leaves the reader closed
            self._slots.put(None)
        for slot in held:
            if slot is not None:
                slot[0].stop()
        if any(slot is not None for slot in held):
            self._engine.stop()

    def read(self, image: bytes, deadline_s: float | None = None) -> Page:
        """The words of one page image. `deadline_s` is what the whole page may take, layout included, from this call
        (None: no limit). Each region's request gets what is left of it, and when it runs out the regions not yet read
        are left unread: the page comes back with the ones that were, `unread` counting the others and a "deadline"
        note saying why."""
        if deadline_s is not None and not _positive(deadline_s, whole=False):
            raise ValueError(f"deadline_s must be a positive number of seconds, not {deadline_s!r}")
        requests = _Requests(None if deadline_s is None else time.monotonic() + deadline_s)
        slot = self._slots.get()
        if slot is None:
            self._slots.put(None)
            raise RuntimeError("the reader is closed")
        folder = Path(tempfile.mkdtemp(prefix="page-", dir=self.settings.work_dir))
        left: list[BaseException] = []  # what the removal of the folder could not remove
        failure: BaseException | None = None
        try:
            page = self._read(folder, slot, image, requests)
        except BaseException as error:
            failure = error
            raise
        finally:
            shutil.rmtree(folder, onexc=lambda _function, _path, error: left.append(error))
            self._slots.put(slot)
            if left and failure is not None:  # the page failed too: its error says so
                failure.add_note("cleanup_failed")
        return replace(page, notes=(*page.notes, "cleanup_failed")) if left else page

    def _read(self, folder: Path, slot: tuple[Any, Any], image: bytes, requests: _Requests) -> Page:
        from minicpmvocr import pipelined_run

        detector, upright = slot
        (folder / "page.png").write_bytes(image)
        config = self._config(folder)
        resources = {"detectors": [detector], "engine": requests.engine(self._engine), "upright": upright}
        counts = pipelined_run(config, resources=resources).get("counts") or {}
        run = Path(config["_meta"]["run_dir"])
        written = list(Path(config["_meta"]["output_dir"]).glob("*.md"))
        # The engine counts a page with a region it could not read as failed too, "partial_failed" in its record, and
        # still writes the page's other regions: that page is read, with `unread` regions. Any other failed page is not.
        partial = sum(row.get("status") == "partial_failed" for row in _records(run))
        if int(counts.get("failed") or 0) > partial or len(written) != 1:
            raise ReadError(_page_error(run) or f"{len(written)} pages written")
        regions, unread = int(counts.get("blocks") or 0), int(counts.get("failed_blocks") or 0)
        if int(counts.get("vlm_blocks", regions) or 0) > unread and not requests.answers:
            # Regions came back and no answer of the server was seen: the cut ones would pass for whole.
            raise ReadError("regions were read and no answer of the model server was seen")
        return Page(plain_text(written[0].read_text(encoding="utf-8")), regions, unread, requests.cut,
                    ("deadline",) if requests.ran_out(unread) else ())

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
                       "max_model_len": s.context_tokens, "startup_timeout_sec": s.startup_timeout_s,
                       "request_timeout_sec": s.request_timeout_s,
                       "request_ready_timeout_sec": s.request_ready_timeout_s},
            "layout": {"enabled": True, "provider": s.layout_provider, "model_dir": str(s.layout_model_dir),
                       "device": s.device, "use_ocr_for_image_block": True}
            | ({"use_layout_deform": True} if s.layout_deform else {}),  # named only when asked: 1.0.5 has no such key
            "upright": upright,
            "pipeline": {"overlap_layout": True, "max_workers": s.regions_at_once,
                         "image_document_scope": "file"},
            "markdown": {"ignore_labels": [], "image_render": "placeholder", "image_format": ""},
            "logging": {"level": "WARNING", "progress_log_every": 10**9},
        }
        return load_config(str(Path(minicpmvocr.__file__).parent / "configs" / "minicpmvocr.yaml"), overrides)
