"""The pages of a PDF or a photo. A PDF gives its own text page by page; a page whose text layer is missing or
unusable (`quality.issue`: a scan, a garbled font) is rendered and read by the caller's OCR engine, any callable that
takes an image and returns an `OcrPage`. PDFium (`pypdfium2`, the `pdf` extra) opens a file page by page, so a PDF of
gigabytes is never whole in memory. Without an engine nothing is started and a note says how many pages were left;
with a time limit, the pages it did not reach are named in `Pages.left`, for `ocr_pdf` to read later."""

from __future__ import annotations

import io
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import Executor, Future, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .guard import Damaged, Problem
from .locales import ENGLISH, Locale
from .marks import superscript
from .quality import issue

__all__ = ["MAX_PAGES", "MAX_PIXELS", "OCR_DPI", "OCR_PARALLEL", "PDFIUM", "STATUSES", "Engine", "OcrPage", "Page",
           "Pages", "clean", "ocr_pdf", "read_image", "read_pdf", "render_scale"]

MAX_PAGES = 50_000  # pages one PDF gives: a court file of thousands is read whole, one past this is cut and said so
OCR_DPI = 300  # the resolution a page is rendered at for OCR: the size engines are trained on
MAX_PIXELS = 40_000_000  # a rendered page is scaled down to this: a poster at 300 dpi would take gigabytes
OCR_PARALLEL = 2  # pages an engine reads at once when the caller gives no executor of its own
# PDFium is not thread-safe: every call into it in this process holds this lock, a caller's own calls included.
PDFIUM = threading.Lock()
# What an engine may say of a page: "uncertain" is read with parts of it missing (a region it did not answer).
STATUSES = frozenset(["read", "uncertain", "empty", "failed"])
_HYPHENATED = re.compile(r"([a-zà-ÿ])-\n([a-zà-ÿ])")
_DIGITS = re.compile(r"[0-9]+")
# A text layer counts as invisible when this share of its characters is drawn with render mode 3; it is sampled at
# most this many times a page, so a page of tens of thousands of characters costs as much as a short one.
INVISIBLE_SHARE = 0.9
_INVISIBLE_SAMPLES = 400
# A footnote mark is set at most this high, relative to the character it follows, and raised at least this much:
# word processors set it at 58-67% of the text, ReportLab at 9 points against 11 (82%).
_MARK_HEIGHT, _MARK_RISE = 0.9, 0.15


@dataclass(frozen=True)
class OcrPage:
    """What an engine read of one image. A failure is `status` "failed" with a `reason`, never an exception: an
    exception an engine raises is the caller's bug and reaches the caller."""

    text: str = ""
    status: str = "failed"
    confidence: float | None = None
    reason: str = ""


Engine = Callable[[bytes], OcrPage]


@dataclass
class Page:
    """One page, numbered from 1. `method` "native" is the PDF's own text; "ocr" is a page the text layer could not
    give, `reason` saying why (then the engine's own reason). `status` is "read", "unread" while no engine has read the
    page, else what the engine said (`STATUSES`). `chars` counts what the page's reader gave: the cleaned text layer,
    or the engine's text as it came. `text` keeps the text layer when the engine gave nothing better."""

    number: int
    text: str = ""
    method: str = "native"
    status: str = "read"
    chars: int = 0
    reason: str = ""
    confidence: float | None = None


@dataclass
class Pages:
    """What a PDF or a photo gave: its `pages` in order (a PDF's first `max_pages`), how many the file has (`total`;
    0 when it could not be opened), how many needed OCR (`scanned`) and how many the OCR gave text for (`ocr`), the
    page numbers the time limit left unread (`left`), and notes for the person reading the text."""

    pages: list[Page] = field(default_factory=list)
    total: int = 0
    scanned: int = 0
    ocr: int = 0
    left: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def clean(text: str) -> str:
    """Extracted text as a reader quotes it: one kind of line end, no NUL or reversed byte-order mark, a word broken
    by a hyphen at a line end joined, runs of spaces made one, at most one blank line in a row."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("\ufffe", "")
    text = _HYPHENATED.sub(r"\1\2", text)
    text = re.sub(r"[ \t\u00a0\u2009\u200b]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def render_scale(width: float, height: float, scale: float, max_pixels: int | None = None) -> float:
    """`scale` for a page `width` x `height` points, lowered so the image stays within `max_pixels` (`MAX_PIXELS`)."""
    limit = MAX_PIXELS if max_pixels is None else max_pixels
    pixels = width * height * scale * scale
    return scale if pixels <= limit else scale * (limit / pixels) ** 0.5


def _box(raw: Any, textpage: Any, index: int) -> tuple[float, float]:
    """The height of character `index` as its font sets it (the loose box, ascent to descent) and its baseline."""
    import ctypes

    rect, x, y = raw.FS_RECTF(), ctypes.c_double(), ctypes.c_double()
    raw.FPDFText_GetLooseCharBox(textpage, index, ctypes.byref(rect))
    raw.FPDFText_GetCharOrigin(textpage, index, ctypes.byref(x), ctypes.byref(y))
    return rect.top - rect.bottom, y.value


def _layer(textpage: Any) -> tuple[str, bool]:
    """A page's own text as a reader sees it, and whether that text is invisible. Digits set smaller and raised after
    the character before them are a footnote mark and are written as superscripts: "€ 1.250,00" with its note 1 never
    reads 1.250,001, nor "27/08/2022" with note 3 as 27/08/20223. Text drawn invisible (render mode 3) is a scanner's
    own reading of the picture beneath it, not words the page shows: the caller's OCR reads the picture instead."""
    from pypdfium2 import raw

    text, handle, count = textpage.get_text_range(), textpage.raw, textpage.count_chars()
    shown = [i for i in range(0, count, max(1, count // _INVISIBLE_SAMPLES))
             if not raw.FPDFText_IsGenerated(handle, i) and not text[i:i + 1].isspace()] if len(text) == count else []
    invisible = sum(raw.FPDFTextObj_GetTextRenderMode(raw.FPDFText_GetTextObject(handle, i))
                    == raw.FPDF_TEXTRENDERMODE_INVISIBLE for i in shown)
    if len(text) != count:  # a character outside the Basic Plane takes two places in the text: no index to trust
        return text, False
    marks: dict[int, tuple[float, float]] = {}  # a mark's index: the height and baseline of the line it is set on
    for run in _DIGITS.finditer(text):  # a mark may follow a digit of the same run: "56" and its note "1" read "561"
        prior = run.start() - 1
        glued = prior >= 0 and not text[prior].isspace() and not raw.FPDFText_IsGenerated(handle, prior)
        line = _box(raw, handle, prior) if glued else None
        for i in range(run.start(), run.end()):
            height, base = _box(raw, handle, i)
            if line and 0 < height <= _MARK_HEIGHT * line[0] and base - line[1] >= _MARK_RISE * line[0]:
                marks[i] = line  # the next digit of the same mark is measured against the same line
            else:
                line = (height, base)
    chars = list(text)
    for i, (height, base) in marks.items():
        chars[i] = superscript(chars[i])
        after = i + 1
        while after < count and text[after] in "\r\n" and raw.FPDFText_IsGenerated(handle, after):
            after += 1
        # PDFium breaks the line where the text comes back down from a mark; the words after it go on the same line.
        if after > i + 1 and after < count and abs(_box(raw, handle, after)[1] - base) < _MARK_RISE * height:
            chars[i + 1:after] = [""] * (after - i - 1)
    return "".join(chars), bool(shown) and invisible >= INVISIBLE_SHARE * len(shown)


def _open(source: bytes | str | Path) -> Any:
    """An open PDFium document; a `Problem` when the `pdf` extra is missing or the file is protected or damaged."""
    try:
        import pypdfium2 as pdfium
    except ImportError as e:
        raise Problem("pdf_reader_missing") from e
    try:
        with PDFIUM:
            return pdfium.PdfDocument(source if isinstance(source, bytes) else str(source))
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise Damaged("pdf_password") from e
        raise Damaged("pdf_damaged") from e


def _close(pdf: Any) -> None:
    with PDFIUM:
        pdf.close()


def _png(pdf: Any, index: int, dpi: int, max_pixels: int | None) -> bytes:
    """Page `index` as a grayscale PNG at `dpi`, within `max_pixels`."""
    with PDFIUM:
        page = pdf[index]
        image = page.render(scale=render_scale(*page.get_size(), dpi / 72, max_pixels), grayscale=True).to_pil()
        page.close()
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _scan(pdf: Any, todo: list[Page], out: Pages, engine: Engine, loc: Locale, *, seconds: float | None, dpi: int,
          max_pixels: int | None, executor: Executor | None, parallel: int) -> int:
    """Reads the pages `todo` with `engine`, `parallel` at a time: each page takes the engine's status, and its text
    when the engine gave some. The pages the time limit did not reach go to `out.left`, with a note. Returns how many
    pages the engine failed on."""
    deadline = None if seconds is None else time.monotonic() + seconds
    pending: list[tuple[Page, Future[OcrPage]]] = []
    failed = 0

    def collect(item: tuple[Page, Future[OcrPage]]) -> None:
        nonlocal failed
        page, future = item
        result = future.result()
        if result.status not in STATUSES:
            raise ValueError(f"an OCR engine answered the status {result.status!r}")
        page.method, page.status, page.chars = "ocr", result.status, len(result.text)
        page.reason, page.confidence = result.reason, result.confidence
        if result.status == "failed":
            failed += 1
            return
        if text := clean(result.text):
            page.text = text
            out.ocr += 1

    with nullcontext(executor) if executor is not None else ThreadPoolExecutor(parallel) as pool:
        for done, page in enumerate(todo):
            if deadline is not None and time.monotonic() > deadline:
                out.left = [p.number for p in todo[done:]]
                out.notes.append(loc.say("ocr_pending", pages=len(out.left)))
                break
            pending.append((page, pool.submit(engine, _png(pdf, page.number - 1, dpi, max_pixels))))
            if len(pending) >= parallel * 2:
                collect(pending.pop(0))
        for item in pending:
            collect(item)
    return failed


def read_pdf(source: bytes | str | Path, *, engine: Engine | None = None, locale: Locale = ENGLISH,
             max_pages: int | None = None, ocr_seconds: float | None = None, dpi: int = OCR_DPI,
             max_pixels: int | None = None, executor: Executor | None = None, parallel: int = OCR_PARALLEL) -> Pages:
    """The pages of a PDF, from its bytes or its path: each page's own text, and the pages without a usable one read
    by `engine` within `ocr_seconds` (no limit when None). `executor` runs the engine, so a caller bounds the pages read
    at once across files; without one a pool of `parallel` threads is made for the call. A protected or damaged file
    never raises: it is `Pages` with a note and `total` 0."""
    limit = MAX_PAGES if max_pages is None else max_pages
    try:
        pdf = _open(source)
    except Problem as e:
        return Pages(notes=[locale.problem(e)])
    out = Pages()
    try:
        with PDFIUM:
            out.total = len(pdf)
        if out.total > limit:
            out.notes.append(locale.say("pdf_pages_cut", read=limit, total=out.total))
        scans: list[Page] = []
        for index in range(min(out.total, limit)):
            with PDFIUM:
                page = pdf[index]
                textpage = page.get_textpage()
                text, invisible = _layer(textpage)
                textpage.close()
                page.close()
            shown = clean(text)
            out.pages.append(Page(index + 1, shown, chars=len(shown)))
            if reason := "invisible_text" if invisible else issue(text):
                out.pages[-1].method, out.pages[-1].status, out.pages[-1].reason = "ocr", "unread", reason
                scans.append(out.pages[-1])
        out.scanned = len(scans)
        if scans and engine is None:
            out.notes.append(locale.say("ocr_missing", pages=len(scans)))
            return out
        failed = _scan(pdf, scans, out, engine, locale, seconds=ocr_seconds, dpi=dpi, max_pixels=max_pixels,
                       executor=executor, parallel=parallel) if scans else 0
    finally:
        _close(pdf)
    if failed:
        out.notes.append(locale.say("ocr_failed", pages=failed))
    if out.ocr and (blank := sum(p.status == "empty" for p in out.pages)):
        out.notes.append(locale.say("ocr_blank", pages=blank))
    return out


def ocr_pdf(source: bytes | str | Path, numbers: list[int], engine: Engine, *, locale: Locale = ENGLISH,
            ocr_seconds: float | None = None, dpi: int = OCR_DPI, max_pixels: int | None = None,
            executor: Executor | None = None, parallel: int = OCR_PARALLEL) -> Pages:
    """The pages `numbers` of a PDF read by `engine` alone, for the pages `read_pdf` left (`Pages.left`). A page the
    time limit did not reach is still "unread". A file that no longer opens raises its `Problem`."""
    pdf = _open(source)
    out = Pages(pages=[Page(n, method="ocr", status="unread") for n in numbers], scanned=len(numbers))
    try:
        with PDFIUM:
            out.total = len(pdf)
        _scan(pdf, out.pages, out, engine, locale, seconds=ocr_seconds, dpi=dpi, max_pixels=max_pixels,
              executor=executor, parallel=parallel)
    finally:
        _close(pdf)
    return out


def read_image(data: bytes, *, engine: Engine | None = None, locale: Locale = ENGLISH,
               executor: Executor | None = None) -> Pages:
    """A photo or a scan as one page, read by `engine` as it was given (PNG, JPEG, TIFF...); without an engine, an
    unread page and a note."""
    if engine is None:
        return Pages([Page(1, method="ocr", status="unread")], total=1, scanned=1, notes=[locale.say("image_no_ocr")])
    result = executor.submit(engine, data).result() if executor is not None else engine(data)
    if result.status not in STATUSES:
        raise ValueError(f"an OCR engine answered the status {result.status!r}")
    text = clean(result.text)
    page = Page(1, text, "ocr", result.status, len(result.text), result.reason, result.confidence)
    return Pages([page], total=1, scanned=1, ocr=1 if text else 0, notes=[] if text else [locale.say("image_blank")])
