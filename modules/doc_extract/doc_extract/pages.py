"""The pages of a PDF or a photo. A PDF gives its own text page by page; a page whose text layer is missing or
unusable (`quality.issue`: a scan, a garbled font) or is a stamp on a picture (pictures cover most of the page, its
text is short for its area) is rendered and read by the caller's OCR engine, any callable that takes an image and
returns an `OcrPage`; the stamp heads the engine's text. PDFium (`pypdfium2`, the `pdf` extra) opens a file page by
page, so a PDF of gigabytes is never whole in memory. A TIFF of several pages (a fax archive, a scanner's batch) is
read page by page the same way, each page decoded only when its turn comes. Without an engine nothing is started and a
note says how many pages were left; with a time limit, the pages it did not reach are named in `Pages.left`, for
`ocr_pdf` (or `ocr_image`) to read later."""

from __future__ import annotations

import io
import re
import struct
import threading
import time
from collections.abc import Callable, Iterable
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
           "Pages", "clean", "image_pages", "ocr_image", "ocr_notes", "ocr_pdf", "read_image", "read_pdf",
           "render_scale"]

MAX_PAGES = 50_000  # pages one PDF or TIFF gives: a court file of thousands is read whole, one past this is cut and said so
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
# A page is a picture with a stamp on it, and goes to OCR with its text layer kept, when pictures cover this share of it
# and its text is under this many visible characters a square centimetre of page (rfc/109). Measured on synthetic
# pages with pdfium's image objects: a scan, margins and all, is covered .79 to 1.00 and a letterhead's logo .02, a
# figure .24, a half-page figure .50, a photograph with its caption .71; a scan's stamp of 100 to 400 characters is
# .2 to .7 a square centimetre of an A4 page (624), a typed page 4 to 6.
IMAGE_SHARE = 0.75
TEXT_DENSITY = 1.0
IMAGE_PAGE = "image_page"  # the reason of such a page
_CM2 = (72 / 2.54) ** 2  # square points in a square centimetre
_PICTURE_OBJECTS, _FORM_DEPTH, _GRID = 4096, 8, 64  # page objects looked at, nested forms followed, cells a side
Box = tuple[float, float, float, float]
Matrix = tuple[float, float, float, float, float, float]
_IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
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
    or the engine's text as it came. `text` keeps the text layer when the engine gave nothing better. `layer` is the
    text layer of a page that is a picture with some text over it (`reason` "image_page"): it heads the engine's text."""

    number: int
    text: str = ""
    method: str = "native"
    status: str = "read"
    chars: int = 0
    reason: str = ""
    confidence: float | None = None
    layer: str = ""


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


def _carried(first: Matrix, then: Matrix) -> Matrix:
    """The matrix that applies `first` and then `then` (PDF's row-vector convention)."""
    (a1, b1, c1, d1, e1, f1), (a2, b2, c2, d2, e2, f2) = first, then
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2, c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


def _pictures(page: Any) -> list[Box]:
    """Where the pictures are on a page: the box (left, bottom, right, top) of each image object in page coordinates,
    one inside a form carried to the page by the matrices of the forms around it. At most `_PICTURE_OBJECTS` page
    objects are looked at and `_FORM_DEPTH` forms deep: a map of ten thousand tiles is read as far as that."""
    import ctypes

    from pypdfium2 import raw

    boxes: list[Box] = []
    seen = 0
    stack: list[tuple[Any, bool, Matrix, int]] = [(page.raw, True, _IDENTITY, 0)]  # owner, is the page, its matrix, depth
    while stack:
        owner, is_page, matrix, depth = stack.pop()
        count = (raw.FPDFPage_CountObjects if is_page else raw.FPDFFormObj_CountObjects)(owner)
        for i in range(count):
            seen += 1
            if seen > _PICTURE_OBJECTS:
                return boxes
            item = (raw.FPDFPage_GetObject if is_page else raw.FPDFFormObj_GetObject)(owner, i)
            kind = raw.FPDFPageObj_GetType(item)
            if kind == raw.FPDF_PAGEOBJ_IMAGE:
                edges = [ctypes.c_float() for _ in range(4)]  # left, bottom, right, top
                if raw.FPDFPageObj_GetBounds(item, *map(ctypes.byref, edges)):
                    left, bottom, right, top = (edge.value for edge in edges)
                    a, b, c, d, e, f = matrix  # the four corners, each moved: a turned form has a box of its own
                    xs = [a * x + c * y + e for x in (left, right) for y in (bottom, top)]
                    ys = [b * x + d * y + f for x in (left, right) for y in (bottom, top)]
                    boxes.append((min(xs), min(ys), max(xs), max(ys)))
            elif kind == raw.FPDF_PAGEOBJ_FORM and depth < _FORM_DEPTH:
                own = raw.FS_MATRIX()
                if raw.FPDFPageObj_GetMatrix(item, ctypes.byref(own)):
                    stack.append((item, False, _carried((own.a, own.b, own.c, own.d, own.e, own.f), matrix), depth + 1))
    return boxes


def _covered(boxes: list[Box], page: Box) -> float:
    """The share of `page` (left, bottom, right, top) that `boxes` cover together, counted on a grid of `_GRID` cells
    a side by the cells whose centre a box holds: a picture drawn twice counts once, and the cost of a page is the
    grid's, whatever the number of pictures."""
    left, bottom, right, top = page
    width, height = right - left, top - bottom
    if width <= 0 or height <= 0:
        return 0.0
    rows = [0] * _GRID
    for x0, y0, x1, y1 in boxes:
        first, last = (max(0, round((x0 - left) / width * _GRID)), min(_GRID, round((x1 - left) / width * _GRID)))
        low, high = (max(0, round((y0 - bottom) / height * _GRID)), min(_GRID, round((y1 - bottom) / height * _GRID)))
        if last > first:
            mask = ((1 << (last - first)) - 1) << first
            for y in range(low, high):
                rows[y] |= mask
    return sum(row.bit_count() for row in rows) / (_GRID * _GRID)


def _stamped(page: Any, text: str) -> bool:
    """Whether a page whose text layer is sound is a picture with some text over it: pictures cover `IMAGE_SHARE` of
    it and its text is under `TEXT_DENSITY` visible characters a square centimetre. A scan the filing system
    stamped is that: the stamp is text, the act is the picture."""
    box = page.get_cropbox()
    area = (box[2] - box[0]) * (box[3] - box[1]) / _CM2
    if area <= 0 or len(re.sub(r"\s", "", text)) > TEXT_DENSITY * area:
        return False  # a page of text: its pictures are not looked for
    return _covered(_pictures(page), box) >= IMAGE_SHARE


def _look(pdf: Any, index: int) -> tuple[str, str]:
    """Page `index`'s own text and what is wrong with it, "" for nothing: "invisible_text" (a scanner's reading under
    the picture), `quality.issue`'s, or `IMAGE_PAGE` (a picture with some text over it)."""
    with PDFIUM:
        page = pdf[index]
        textpage = page.get_textpage()
        text, invisible = _layer(textpage)
        textpage.close()
        reason = "invisible_text" if invisible else issue(text) or (IMAGE_PAGE if _stamped(page, text) else "")
        page.close()
    return text, reason


def _headed(layer: str, text: str) -> str:
    """The engine's text for a page, headed by the page's text layer (its stamp) unless the engine read that too."""
    if not layer or "".join(layer.split()) in "".join(text.split()):
        return text
    return f"{layer}\n\n{text}"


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
    import pypdfium2 as pdfium

    try:
        with PDFIUM:
            page = pdf[index]
            image = page.render(scale=render_scale(*page.get_size(), dpi / 72, max_pixels), grayscale=True).to_pil()
            page.close()
    except pdfium.PdfiumError as e:  # a page that does not load, or does not draw: it fails alone
        raise _Unrendered("image_damaged") from e
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class _Unrendered(Exception):
    """A page that gave no image to read (a TIFF page that does not decode); its reason is the page's."""


def _frames(data: bytes) -> int:
    """How many pages a TIFF holds, counted on its chain of image directories without decoding any (classic and
    BigTIFF, at most `MAX_PAGES`, a chain that loops or runs off the file ends the count); 1 for any other image."""
    if data[:4] not in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        return 1
    order, big = "<" if data[:2] == b"II" else ">", data[2:4] in (b"+\x00", b"\x00+")
    count_of, link_of, entry = ("Q", "Q", 20) if big else ("H", "I", 12)
    seen: set[int] = set()
    try:
        offset = struct.unpack_from(order + link_of, data, 8 if big else 4)[0]
        while offset and offset not in seen and len(seen) < MAX_PAGES:
            seen.add(offset)
            entries = struct.unpack_from(order + count_of, data, offset)[0]
            offset = struct.unpack_from(order + link_of, data, offset + struct.calcsize(count_of) + entries * entry)[0]
    except struct.error:
        pass
    return max(1, len(seen))


def image_pages(data: bytes) -> int:
    """How many pages an image holds: a TIFF's pages, else 1."""
    return _frames(data)


def _frame(image: Any, number: int, max_pixels: int | None) -> bytes:
    """Page `number` of an open TIFF as a PNG, within `max_pixels`; `_Unrendered` when it does not decode."""
    try:
        image.seek(number - 1)
        page = image.copy()
        if page.mode not in ("1", "L", "RGB"):
            page = page.convert("RGB")
        scale = render_scale(page.width, page.height, 1.0, max_pixels)
        if scale < 1:
            page = page.resize((max(1, round(page.width * scale)), max(1, round(page.height * scale))))
        buffer = io.BytesIO()
        page.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception as e:  # damaged or hostile: Pillow raises what the damage asks (TypeError, SyntaxError, KeyError...)
        raise _Unrendered("image_damaged") from e


def _scan(todo: list[Page], out: Pages, engine: Engine, image: Callable[[int], bytes], *, seconds: float | None,
          executor: Executor | None, parallel: int) -> None:
    """Reads the pages `todo` with `engine`, `parallel` at a time, `image` giving each page's picture by its number:
    each page takes the engine's status, and its text when the engine gave some. The pages the time limit did not
    reach go to `out.left`; a page that gives no picture fails alone."""
    deadline = None if seconds is None else time.monotonic() + seconds
    pending: list[tuple[Page, Future[OcrPage]]] = []

    def collect(item: tuple[Page, Future[OcrPage]]) -> None:
        page, future = item
        result = future.result()
        if result.status not in STATUSES:
            raise ValueError(f"an OCR engine answered the status {result.status!r}")
        page.method, page.status, page.chars = "ocr", result.status, len(result.text)
        page.reason, page.confidence = result.reason, result.confidence
        if result.status != "failed" and (text := clean(result.text)):
            page.text = _headed(page.layer, text)
            out.ocr += 1

    with nullcontext(executor) if executor is not None else ThreadPoolExecutor(parallel) as pool:
        for done, page in enumerate(todo):
            if deadline is not None and time.monotonic() > deadline:
                out.left = [p.number for p in todo[done:]]
                break
            try:
                picture = image(page.number)
            except _Unrendered as e:
                page.method, page.status, page.reason = "ocr", "failed", str(e)
                continue
            pending.append((page, pool.submit(engine, picture)))
            if len(pending) >= parallel * 2:
                collect(pending.pop(0))
        for item in pending:
            collect(item)


def ocr_notes(pages: Iterable[Page], loc: Locale) -> list[str]:
    """The notes on a document's scanned pages as they stand: those no engine has read yet (a time limit left them for
    a later reading), those the engine failed, and, once it gave some page text, those it found without any. A caller
    that reads the pages left later (`ocr_pdf`, `ocr_image`) into the pages it keeps says its notes again from here,
    the ones said before taken away with `Locale.said`, so a count is never left at an earlier reading's."""
    scanned = [p for p in pages if p.method == "ocr"]
    left, failed, blank = (sum(p.status == status for p in scanned) for status in ("unread", "failed", "empty"))
    notes = [loc.say("ocr_pending", pages=left)] if left else []
    if failed:
        notes.append(loc.say("ocr_failed", pages=failed))
    if blank and any(p.status in ("read", "uncertain") for p in scanned):
        notes.append(loc.say("ocr_blank", pages=blank))
    return notes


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
    import pypdfium2 as pdfium  # _open found it

    out = Pages()
    try:
        with PDFIUM:
            out.total = len(pdf)
        if out.total > limit:
            out.notes.append(locale.say("pdf_pages_cut", read=limit, total=out.total))
        scans: list[Page] = []
        for index in range(min(out.total, limit)):
            try:
                text, reason = _look(pdf, index)
            except pdfium.PdfiumError:  # a page that does not load: the pages before it stand, and the note says the rest is lost
                out.notes.append(locale.say("pdf_damaged"))
                break
            shown = clean(text)
            out.pages.append(Page(index + 1, shown, chars=len(shown)))
            if reason:
                page = out.pages[-1]
                page.method, page.status, page.reason = "ocr", "unread", reason
                page.layer = shown if reason == IMAGE_PAGE else ""
                scans.append(page)
        out.scanned = len(scans)
        if scans and engine is None:
            out.notes.append(locale.say("ocr_missing", pages=len(scans)))
            return out
        if scans:
            _scan(scans, out, engine, lambda n: _png(pdf, n - 1, dpi, max_pixels), seconds=ocr_seconds,
                  executor=executor, parallel=parallel)
    finally:
        _close(pdf)
    out.notes += ocr_notes(out.pages, locale)
    return out


def ocr_pdf(source: bytes | str | Path, numbers: list[int], engine: Engine, *, locale: Locale = ENGLISH,
            ocr_seconds: float | None = None, dpi: int = OCR_DPI, max_pixels: int | None = None,
            executor: Executor | None = None, parallel: int = OCR_PARALLEL) -> Pages:
    """The pages `numbers` of a PDF read by `engine` alone, for the pages `read_pdf` left (`Pages.left`). A page the
    time limit did not reach is still "unread". The notes count these pages alone (`ocr_notes`). A file that no longer
    opens raises its `Problem`."""
    pdf = _open(source)
    out = Pages(pages=[Page(n, method="ocr", status="unread") for n in numbers], scanned=len(numbers))
    try:
        with PDFIUM:
            out.total = len(pdf)
        for page in out.pages:  # a picture with a stamp over it keeps its stamp, as `read_pdf` keeps it
            text, reason = _look(pdf, page.number - 1)
            page.layer = clean(text) if reason == IMAGE_PAGE else ""
        _scan(out.pages, out, engine, lambda n: _png(pdf, n - 1, dpi, max_pixels), seconds=ocr_seconds,
              executor=executor, parallel=parallel)
    finally:
        _close(pdf)
    out.notes = ocr_notes(out.pages, locale)
    return out


def _tiff(data: bytes) -> Any:
    """An open multi-page TIFF; None without Pillow (the `pdf` extra) or when it does not open."""
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        return Image.open(io.BytesIO(data))
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def read_image(data: bytes, *, engine: Engine | None = None, locale: Locale = ENGLISH,
               executor: Executor | None = None, ocr_seconds: float | None = None, max_pages: int | None = None,
               max_pixels: int | None = None, parallel: int = OCR_PARALLEL) -> Pages:
    """A photo or a scan, read by `engine`: one page as it was given (PNG, JPEG, TIFF...), or a TIFF of several pages
    page by page, each a PNG within `max_pixels`, within `ocr_seconds` and `max_pages` as `read_pdf` reads a PDF's
    scans (the pages left go to `Pages.left`, for `ocr_image`). Without an engine, unread pages and a note; without
    Pillow a TIFF of several pages is read as its first page alone, and a note says how many were not."""
    total = _frames(data)
    if engine is None:
        note = locale.say("image_no_ocr") if total == 1 else locale.say("ocr_missing", pages=total)
        return Pages([Page(n, method="ocr", status="unread") for n in range(1, min(total, MAX_PAGES) + 1)],
                     total=total, scanned=total, notes=[note])
    image = _tiff(data) if total > 1 else None
    if image is not None:
        limit = MAX_PAGES if max_pages is None else max_pages
        out = Pages([Page(n, method="ocr", status="unread") for n in range(1, min(total, limit) + 1)], total=total)
        out.scanned = len(out.pages)
        if total > limit:
            out.notes.append(locale.say("pdf_pages_cut", read=limit, total=total))
        with image:
            _scan(out.pages, out, engine, lambda n: _frame(image, n, max_pixels), seconds=ocr_seconds,
                  executor=executor, parallel=parallel)
        out.notes += ocr_notes(out.pages, locale)
        return out
    result = executor.submit(engine, data).result() if executor is not None else engine(data)
    if result.status not in STATUSES:
        raise ValueError(f"an OCR engine answered the status {result.status!r}")
    text = clean(result.text)
    page = Page(1, text, "ocr", result.status, len(result.text), result.reason, result.confidence)
    notes = [] if text else [locale.say("image_blank")]
    if total > 1:  # no Pillow to take the pages apart: the engine read what it reads of the file, the first page
        notes.append(locale.say("image_pages_unread", pages=total - 1))
    return Pages([page], total=total, scanned=1, ocr=1 if text else 0, notes=notes)


def ocr_image(data: bytes, numbers: list[int], engine: Engine, *, locale: Locale = ENGLISH,
              ocr_seconds: float | None = None, max_pixels: int | None = None, executor: Executor | None = None,
              parallel: int = OCR_PARALLEL) -> Pages:
    """The pages `numbers` of a TIFF read by `engine`, for the pages `read_image` left (`Pages.left`), as `ocr_pdf`
    reads a PDF's. A file that no longer opens as a TIFF of several pages raises `Damaged`."""
    image = _tiff(data) if (total := _frames(data)) > 1 else None
    if image is None:
        raise Damaged("image_damaged")
    out = Pages(pages=[Page(n, method="ocr", status="unread") for n in numbers], total=total, scanned=len(numbers))
    with image:
        _scan(out.pages, out, engine, lambda n: _frame(image, n, max_pixels), seconds=ocr_seconds,
              executor=executor, parallel=parallel)
    out.notes = ocr_notes(out.pages, locale)
    return out
