"""The case file of a conversation: every attachment the user gave, read once and kept for the whole thread.

A user's request is about the papers ("opponi questo decreto", "cosa dice la perizia sui vizi?"), and a
case often arrives as many files at once. So every attachment - sent with a run, or uploaded on its own as
soon as it is picked - is read into pages (the PDF text layer, OCR for scanned pages and photos, DOCX; every
other format a user receives, from spreadsheets to PEC mail, archives and signed envelopes, through `formats`),
split into passages and indexed in the thread's own SQLite file.
Every later turn of the same conversation then gets, without spending a model call:
- a card per document: kind, court and R.G., dates, amounts, pages - what the user writes on the folder;
- the passages that match the request, each with [file, p. N];
- two server tools to read further: cerca_negli_allegati and leggi_allegato.
The text stays on this server, never in the logs, and is deleted after `ttl_days` without use.
"""

from __future__ import annotations

import functools
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from doc_extract import OcrPage, Page, Problem, identifiers
from doc_extract import pages as doc_pages

from ..kit.amounts import amounts_in, show_amount, whole_pattern
from ..kit.dates import DATE, date_pattern, dates_in, parse_date, show_date
from ..kit.lexicon import ITALIAN_STOPWORDS, REQUEST_WORDS, VERB_NOUNS, fts_query
from ..kit.limits import MAX_DOCS, MAX_FILE_BYTES, UPLOAD_CHUNK_BYTES
from . import formats, ocr, outline
from .matrix import ranked
from .precedents import card_note
from .provenance import render_passage
from .references import CASE_FILE_REMINDER, WHOLE_CASE_FILE

_MB = 1024 * 1024
STAMP_STEP_S = 0.001
MAX_PAGES = doc_pages.MAX_PAGES
OCR_DOCUMENT_SECONDS = 900
# The scanned pages one background OCR step reads past the deadline, between other uploads (a minute or two).
OCR_BATCH_PAGES = 40
OCR_PENDING = formats.OCR_PENDING
# A format other than PDF is read whole in memory: past this it is kept, not read.
MAX_READ_BYTES = 512 * _MB
# Free disk an upload must leave, for every other case file and for the server itself.
DISK_RESERVE_BYTES = 2 * 1024 * _MB
# A chunked upload never completed is removed after this.
SPOOL_TTL_S = 86400
OCR_PARALLEL = ocr.WORKERS
OCR_DPI = doc_pages.OCR_DPI
RENDER_MAX_PIXELS = doc_pages.MAX_PIXELS
# What `extract_file` reads of a file before it knows its format: enough for every signature `formats.sniff` looks at.
SNIFF_BYTES = 4096
CHUNK_CHARS = 1100
SECTION_CHARS = 3000
CONTEXT_BUDGET = 7000
FULL_TEXT_CHARS = 6000
READ_BUDGET = 7000
SEARCH_BUDGET = 5000
HEAD_CHARS = 3000
ROLL_CHARS = 20000
INCIPIT_CHARS = 220
INCIPIT_SHOWN = 160
CARD_AMOUNTS = 6
LINE_AMOUNTS = 4
LINE_DATES = 6
PASSAGE_OVERHEAD = 40
MAP_CHARS = 1800
ANCHOR_CHARS = 60
NAMED_HITS = 12
ANY_HITS = 24
COURT_CANDIDATES = 160
COURT_HITS = 10
TOOL_HITS = 12
INTERNAL = "note interne"
INJUNCTION = "decreto ingiuntivo"
NOTICE = "relata di notifica"
NOTICE_KINDS = (NOTICE, INJUNCTION)
_INTERNAL_NAME = re.compile(r"(?i)(?:^|[\W_])(?:note|appunti|promemoria|memo)(?:[\W_]|$)")
_log = logging.getLogger(__name__)

_SCHEMA = """
PRAGMA journal_mode=WAL;
-- A removed document keeps its row (`removed`, its text gone): the numbers of the others never shift, and an
-- atto already written with "(doc. 4)" still means the same file.
CREATE TABLE IF NOT EXISTS docs(id INTEGER PRIMARY KEY, sha TEXT UNIQUE, text_sha TEXT, name TEXT, mime TEXT,
                                pages INTEGER, chars INTEGER, card TEXT, added REAL, removed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS pages(doc_id INTEGER, page INTEGER, text TEXT, PRIMARY KEY(doc_id, page));
CREATE TABLE IF NOT EXISTS originals(doc_id INTEGER PRIMARY KEY, data BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS uploads(sha TEXT PRIMARY KEY, doc_id INTEGER, name TEXT, mime TEXT, data BLOB, added REAL);
-- A running extraction can commit only while its unique lease survives deletion.
CREATE TABLE IF NOT EXISTS ingestions(token TEXT PRIMARY KEY, sha TEXT NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, doc_id INTEGER, page INTEGER, text TEXT);
-- Other names of a document kept once ("decreto.pdf.p7m" for "decreto.pdf"): the atto cites them as its doc. N.
CREATE TABLE IF NOT EXISTS aliases(name TEXT PRIMARY KEY, doc_id INTEGER);
-- What the server derived from the documents (the matrix of a decision): computed once, gone with them.
CREATE TABLE IF NOT EXISTS notes(key TEXT PRIMARY KEY, data TEXT);
-- Delivery is an audit of model-visible text, never proof that the model understood it.
CREATE TABLE IF NOT EXISTS deliveries(sha TEXT, page INTEGER, page_sha TEXT, intervals TEXT, updated REAL,
                                       PRIMARY KEY(sha, page, page_sha));
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, content='chunks', content_rowid='id',
                                                         tokenize='unicode61 remove_diacritics 2');
"""

_PDFIUM = doc_pages.PDFIUM  # one lock for every PDFium call in the process, doc_extract's own included
_OCR = ThreadPoolExecutor(OCR_PARALLEL, thread_name_prefix="ocr")


class AttachmentError(Exception):
    """A file that cannot be added: too big, empty, too many files."""


class UploadOffset(Exception):
    """A chunk sent at another offset than the end of what arrived: the app resumes from `received`."""

    def __init__(self, received: int) -> None:
        super().__init__(received)
        self.received = received


@dataclass
class Extracted:
    pages: list[str]
    scanned: int = 0
    notes: list[str] = field(default_factory=list)
    sections: bool = False
    quality: list[dict[str, Any]] = field(default_factory=list)
    total_pages: int = 0
    content_complete: bool = True
    # Whether the background OCR can reopen the original for the pages the deadline left: only a PDF the user gave
    # as it is, never one read out of a mail, an archive or an envelope.
    resumable: bool = True
    # The kinds of non-text content the readers left out (`doc_extract`'s `Read.omitted`: image, chart, media): said, and
    # never counted as text missing, so `content_complete` stays the text's alone.
    omitted_objects: tuple[str, ...] = ()

    def coverage(self) -> dict[str, Any]:
        pages = self.quality or [{"page": n, "method": "text", "status": "read" if text else "empty",
                                 "chars": len(text), "confidence": None}
                                for n, text in enumerate(self.pages, 1)]
        total = self.total_pages or len(self.pages)
        return {"total": total, "indexed": len(self.pages), "omitted": max(0, total-len(self.pages)),
                "unit": "section" if self.sections else "page", "pages": pages,
                "unextracted_content": not self.content_complete, "resumable": self.resumable,
                "omitted_objects": list(self.omitted_objects),
                "complete": self.content_complete and bool(total) and total == len(pages) and all(p["status"] == "read" for p in pages)}


_clean = doc_pages.clean


def ocr_available() -> bool:
    """Scanned pages are read only by the isolated worker (daylex-ocr): without its socket there is no OCR here."""
    return bool(os.environ.get("OCR_WORKER_SOCKET"))


def render_scale(width: float, height: float, scale: float) -> float:
    """`scale` for a page `width` x `height` points, lowered to stay within RENDER_MAX_PIXELS."""
    return doc_pages.render_scale(width, height, scale, RENDER_MAX_PIXELS)


def _worker(image: bytes) -> OcrPage:
    """One page read by the isolated worker, as `doc_extract` takes it from an OCR engine, its identifiers checked
    (`identifiers.ITALIAN`): a look-alike the shape forbids put back; a failed check, a figure grouped wrong or a
    legal reference one character off a known one, an uncertain page."""
    result = ocr.read_page(image)
    return identifiers.verified(OcrPage(result.text, result.outcome(), result.mean_confidence, result.reason))


def _engine() -> doc_pages.Engine | None:
    """The OCR engine of this machine: the worker when it runs here, else None."""
    return _worker if ocr_available() else None


def _quality(page: Page) -> dict[str, Any]:
    """A page's coverage as the case file keeps it: its own text, a scanned page not read yet, or what the OCR read."""
    if page.method == "native":
        return {"page": page.number, "method": "native", "status": page.status, "chars": page.chars, "confidence": None}
    if page.status == "unread":
        return {"page": page.number, "method": "ocr", "status": "unread", "chars": page.chars, "confidence": None,
                "reason": page.reason}
    return {"page": page.number, "method": "ocr", "status": page.status, "confidence": page.confidence,
            "chars": page.chars, "reason": page.reason}


# How whole the text an OCR reading gives a page is: read whole, read with words missing; any other status gives none.
_OCR_TEXT = {"read": 2, "uncertain": 1}


def _replaces(new: dict[str, Any], held: dict[str, Any]) -> bool:
    """Whether the OCR reading `new` gives a page text at least as whole as the reading the page `held`."""
    return new.get("status") in _OCR_TEXT and _OCR_TEXT[new["status"]] >= _OCR_TEXT.get(held.get("status"), 0)


def _pdf(source: bytes | Path) -> Extracted:
    """A PDF's pages, read by `doc_extract` in Italian: from bytes, or from a file PDFium reads page by page (a court
    file of gigabytes); the scanned ones by the OCR worker until OCR_DOCUMENT_SECONDS, the rest left to the
    background (`continue_ocr`)."""
    found = doc_pages.read_pdf(source, engine=_engine(), locale=formats.LOCALE, max_pages=MAX_PAGES,
                               ocr_seconds=OCR_DOCUMENT_SECONDS, dpi=OCR_DPI, max_pixels=RENDER_MAX_PIXELS,
                               executor=_OCR, parallel=OCR_PARALLEL)
    return Extracted([p.text for p in found.pages], scanned=found.scanned, notes=found.notes,
                     quality=[_quality(p) for p in found.pages], total_pages=found.total)


def _image(data: bytes) -> Extracted:
    """A photo, one page read by the OCR worker; without one, an empty page and a note. A TIFF of several pages (a
    fax archive) is read as a scanned PDF is: page by page until OCR_DOCUMENT_SECONDS, the rest left to the
    background (`continue_ocr`)."""
    found = doc_pages.read_image(data, engine=_engine(), locale=formats.LOCALE, executor=_OCR,
                                 ocr_seconds=OCR_DOCUMENT_SECONDS, max_pages=MAX_PAGES, max_pixels=RENDER_MAX_PIXELS,
                                 parallel=OCR_PARALLEL)
    return Extracted([p.text for p in found.pages], scanned=found.scanned, notes=found.notes,
                     quality=[_quality(p) for p in found.pages if found.total > 1 or p.status != "unread"],
                     total_pages=found.total)


def _docx(data: bytes) -> Extracted:
    try:
        found = formats.read_docx(data)
    except Problem:
        return Extracted([], notes=["DOCX danneggiato o troppo grande"])
    result = _sections(found.text)
    result.content_complete = found.complete
    result.omitted_objects = found.omitted
    result.notes.extend(found.notes)
    return result


def _sections(text: str) -> Extracted:
    text = _clean(text)
    sections: list[str] = []
    while text:
        cut = len(text) if len(text) <= SECTION_CHARS else (text.rfind("\n", 0, SECTION_CHARS) + 1
                                                           or text.rfind(" ", 0, SECTION_CHARS) + 1 or SECTION_CHARS)
        sections.append(text[:cut].strip())
        text = text[cut:].lstrip()
    return Extracted(sections or [""], sections=True)


def _as_pdf(kind: str | None, name: str, mime: str) -> bool:
    """Whether a file goes to the PDF reader: its content says PDF; or nothing in it says what it is, and its name or
    type says PDF, so the user hears it is damaged rather than of an unknown format."""
    return kind == "pdf" or kind is None and (name.lower().endswith(".pdf") or mime == "application/pdf")


def extract(name: str, mime: str, data: bytes, depth: int = 0) -> Extracted:
    """A file's pages, whatever its format (rfc/051): `formats.sniff` names it from its content. PDF, photos and Word
    have their readers here; every other format is read by `formats`, and the files it holds are read again, one
    level deeper (`depth`)."""
    kind = formats.sniff(name, data)
    if _as_pdf(kind, name, mime):
        return _pdf(data)
    if kind == "image":
        return _image(data)
    if kind == "docx":
        return _docx(data)
    if kind is None:
        return Extracted([], notes=["formato non riconosciuto: file conservato, non letto"], content_complete=False)
    return _read(formats.read(kind, name, data), depth)


_CONTAINED_OCR = ("{} pagine scansionate non lette nel tempo dell'OCR: per leggerle, caricare da solo il PDF che le "
                  "contiene")


def _read(found: formats.Read, depth: int) -> Extracted:
    """What `formats` read, as the case file keeps it: the text in sections, each sheet or slide starting its own, then
    every file inside, read again and appended as sections under its name (rfc/051). An envelope that holds one file
    and says nothing else (.p7m, a photo turned PNG, a PDF LibreOffice made) is that file, page by page."""
    if not found.text.strip() and not found.units and len(found.parts) == 1:
        out = _part(*found.parts[0], depth)
        out.notes[:0] = found.notes
    else:
        units = found.units if found.units is not None else [found.text]
        out = Extracted([s for unit in units for s in _sections(unit).pages if s], sections=True,
                        notes=list(found.notes))
        for name, mime, data in found.parts:
            _append(out, name, _part(name, mime, data, depth))
        out.resumable = not found.parts
    out.content_complete = out.content_complete and found.complete
    out.omitted_objects = _kinds(out.omitted_objects, found.omitted)
    return out


_OBJECTS = {"image": "immagini", "chart": "grafici", "media": "audio o video"}  # `Read.omitted`, as the case file says it


def _kinds(*groups: tuple[str, ...]) -> tuple[str, ...]:
    """The kinds of non-text content left out of a file and of the files inside it, each once, in a fixed order."""
    return tuple(sorted(set().union(*groups)))


def _part(name: str, mime: str, data: bytes, depth: int) -> Extracted:
    """A file read out of another, one level deeper. The background OCR reopens only a file the user gave as it is,
    so the scanned pages the deadline left here are said to be unread, with what to do."""
    if depth >= formats.MAX_DEPTH:
        return Extracted([], notes=[f"file annidato oltre {formats.MAX_DEPTH} livelli: non letto"], content_complete=False)
    out = extract(name, mime, data, depth + 1)
    out.resumable = False
    left = len(_ocr_left({"coverage": {"pages": out.quality}}))
    out.notes = [n for n in out.notes if not n.startswith(OCR_PENDING)] + ([_CONTAINED_OCR.format(left)] if left else [])
    return out


def _append(out: Extracted, name: str, inner: Extracted) -> None:
    """`inner`, a file inside the one `out` reads, after the sections `out` has: its first headed by its name, its
    pages numbered on, its notes naming it."""
    if not out.quality:
        out.quality = out.coverage()["pages"]
    offset = len(out.pages)
    if inner.pages:
        out.pages += [f"— allegato: {name} —\n{inner.pages[0]}".rstrip(), *inner.pages[1:]]
        out.quality += [{**p, "page": p["page"] + offset} for p in inner.coverage()["pages"]]
    out.notes += [f"{name}: {note}" for note in inner.notes]
    out.omitted_objects = _kinds(out.omitted_objects, inner.omitted_objects)
    out.scanned += inner.scanned
    out.content_complete = out.content_complete and inner.content_complete and len(inner.pages) >= inner.total_pages


def extract_file(name: str, mime: str, path: Path) -> Extracted:
    """`extract` for a file on disk. A PDF is read from the file, never whole in memory; any other format is read
    whole, up to MAX_READ_BYTES."""
    with path.open("rb") as f:
        head = f.read(SNIFF_BYTES)
    if _as_pdf(formats.sniff(name, head), name, mime):
        return _pdf(path)
    if path.stat().st_size > MAX_READ_BYTES:
        return Extracted([], notes=[f"file oltre {MAX_READ_BYTES // _MB} MB in questo formato: conservato, non letto"])
    return extract(name, mime, path.read_bytes())


_KINDS = [(kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in (
    (INTERNAL, r"^\W*(?:note|appunti|promemoria)\b(?!\s+(?:scritte|di\s+trattazione|autorizzat|difensiv|conclusiv))|"
               r"\bnote\s+(?:del|per\s+il)\s+client|\bappunti\s+(?:del|per|sul|di)\b"),
    (INJUNCTION, r"decreto\s+ingiuntivo|\bingiunge\b"),
    ("atto di citazione", r"atto\s+di\s+citazione|\bcita\s+(?:a\s+comparire|in\s+giudizio)"),
    ("comparsa", r"comparsa\s+(?:di\s+costituzione|conclusionale|di\s+risposta)"),
    ("memoria", r"memoria\s+(?:ex\s+art|difensiva|integrativa|autorizzata|di\s+replica)|note\s+(?:scritte|di\s+trattazione)"),
    ("ricorso", r"\bricorso\b"),
    ("sentenza", r"\bsentenza\b|in\s+nome\s+del\s+popolo\s+italiano"),
    ("ordinanza", r"\bordinanza\b"),
    ("verbale d'udienza", r"verbale\s+(?:di|dell['’])\s*udienza"),
    ("perizia / consulenza tecnica", r"consulenza\s+tecnica|\bC\.?\s?T\.?\s?[UP]\.?\b|\bperizia\b|relazione\s+tecnica"),
    ("contratto", r"\bcontratto\b|scrittura\s+privata|\bconvengono\b|\btra\s+le\s+parti\b"),
    ("diffida / messa in mora", r"\bdiffida\b|messa\s+in\s+mora|costituzione\s+in\s+mora"),
    ("fattura", r"\bfattura\b"),
    ("estratto conto", r"estratto\s+(?:di\s+)?conto"),
    ("visura", r"\bvisura\b"),
    ("procura alle liti", r"procura\s+(?:alle\s+liti|speciale)"),
    (NOTICE, r"relata\s+di\s+notific"),
    ("lettera / PEC", r"\bspett\.?(?:le)?\b|\begregi\w*|\bgentil\w*\s+(?:sig|dott|avv)|posta\s+elettronica\s+certificata"),
)]
_COURT = re.compile(r"\b(Tribunale(?:[ \t]+ordinario)?|Corte[ \t]+d['’][ \t]?appello|Giudice[ \t]+di[ \t]+pace|"
                    r"Corte[ \t]+di[ \t]+cassazione|T\.?[ \t]?A\.?[ \t]?R\.?)[ \t]+(?:di[ \t]+|del[ \t]+|per[ \t]+(?:il|la)[ \t]+)?"
                    r"([A-Za-zÀ-ÿ'’]{3,}(?:[ \t]+(?!(?:sezion|sez\b|ufficio|giudice|il\b|la\b|in\b|nel|del|r\.?\s?g|n\.)\w*)"
                    r"[A-Za-zÀ-ÿ]{4,})?)", re.IGNORECASE)
_ROLL_AFTER = re.compile(r"\bR\.?\s?G\.?(?:\s?N\.?\s?R\.?)?[ \t]*(?:n\.?[ \t]*)?(\d{1,6}[ \t]*/[ \t]*\d{2,4})", re.IGNORECASE)
_ROLL_BEFORE = re.compile(r"\bn\.[ \t]*(\d{1,6}[ \t]*/[ \t]*\d{4})[ \t]*R\.?\s?G\b", re.IGNORECASE)


def _title(text: str) -> str:
    """"TRIBUNALE" -> "Tribunale", "T.A.R." stays; words written normally are left alone."""
    return " ".join(w.capitalize() if w.isupper() and "." not in w else w for w in text.split())


_OCR_NOTE = "{} pagine lette con OCR (cifre e nomi da verificare)"
_OCR_NOTE_FOUND = re.compile(re.escape(_OCR_NOTE).replace(r"\{\}", r"(\d+)"))
_OCR_FOR_THE_MODEL = (r"\1 pagine lette con OCR: riporta cifre e nomi come sono; segnala solo un contrasto tra "
                      r"due punti del fascicolo")


def ocr_documents(cards: list[dict[str, Any]]) -> frozenset[int]:
    """Document numbers whose extracted text includes OCR; no page-level OCR flag is persisted."""
    return frozenset(int(card["index"]) for card in cards
                     if any(_OCR_NOTE_FOUND.fullmatch(note) for note in card.get("notes") or []))


def _ocr_read(coverage: list[dict[str, Any]]) -> int:
    """The pages of a document's coverage the OCR gave text for, whole or with words missing: the count `_OCR_NOTE`
    says, at the attachment and after every later reading alike (rfc/069)."""
    return sum(p.get("method") == "ocr" and p.get("status") in _OCR_TEXT for p in coverage)


# The notes `doc_extract` counts a document's scanned pages with (`pages.ocr_notes`), said again after a later reading.
_OCR_COUNTED = ("ocr_pending", "ocr_failed", "ocr_blank", "ocr_missing")


def _ocr_notes(notes: list[str], coverage: list[dict[str, Any]]) -> list[str]:
    """A document's `notes` with what its OCR read said again from its pages as they now stand (rfc/069): the pages
    read first, the other notes as they were, then the pages still to read, failed or without text. The counts said
    before go, so no note is there twice nor left at an earlier reading's count. Only for a file the OCR reopens (a PDF
    or a TIFF given as it is): the notes on a file read out of another name it, and are its own."""
    pages = [Page(p["page"], method=p.get("method", ""), status=p.get("status", "")) for p in coverage]
    kept = [n for n in notes if not (_OCR_NOTE_FOUND.fullmatch(n) or n.startswith((OCR_PENDING, "Tempo OCR"))
                                     or any(formats.LOCALE.said(key, n) for key in _OCR_COUNTED))]
    read = _ocr_read(coverage)
    return ([_OCR_NOTE.format(read)] if read else []) + kept + doc_pages.ocr_notes(pages, formats.LOCALE)


def _card(name: str, mime: str, extracted: Extracted) -> dict[str, Any]:
    text = "\n".join(extracted.pages)
    head = text[:HEAD_CHARS]
    found = [(m.start(), kind) for kind, pattern in _KINDS if (m := pattern.search(head))]
    court = _COURT.search(head)
    roll = _ROLL_AFTER.search(text[:ROLL_CHARS]) or _ROLL_BEFORE.search(text[:ROLL_CHARS])
    dates = sorted(dates_in(text))
    amounts = sorted(amounts_in(text), reverse=True)
    notes = list(extracted.notes)
    if read := _ocr_read(extracted.coverage()["pages"]):
        notes.insert(0, _OCR_NOTE.format(read))
    kind = min(found)[1] if found else ""
    if not kind and _INTERNAL_NAME.search(name):
        kind = INTERNAL
    return {
        "kind": kind,
        "court": f"{_title(court[1])} di {_title(court[2])}" if court else "",
        "rg": re.sub(r"\s", "", roll[1]) if roll else "",
        "dates": [show_date(d) for d in dates],
        "amounts": [show_amount(a) for a in amounts[:CARD_AMOUNTS]],
        "incipit": re.sub(r"\s+", " ", text[:INCIPIT_CHARS]).strip(),
        "notes": notes,
        "sections": extracted.sections,
        "mime": mime,
    }


def _card_line(index: int, name: str, pages: int, card: dict[str, Any], new: bool, short: bool = False,
               precedent: str = "") -> str:
    unit = "sezioni" if card.get("sections") else "pagine"
    bits = [b for b in (card.get("kind"), card.get("court"), f"R.G. {card['rg']}" if card.get("rg") else "",
                        f"{pages} {unit}") if b]
    line = f"{index}. {name} - {' · '.join(bits)}"
    if not short:
        dates = card.get("dates") or []
        if dates:
            edge = LINE_DATES // 2
            shown = dates if len(dates) <= LINE_DATES else dates[:edge] + ["…"] + dates[-edge:]
            line += f" · date: {', '.join(shown)}"
        if card.get("amounts"):
            line += f" · importi: {', '.join(card['amounts'][:LINE_AMOUNTS])}"
        ocr = [_OCR_NOTE_FOUND.sub(_OCR_FOR_THE_MODEL, n) for n in card.get("notes") or []
               if _OCR_NOTE_FOUND.fullmatch(n)]
        warnings = [n for n in card.get("notes") or [] if not _OCR_NOTE_FOUND.fullmatch(n)]
        if ocr:
            line += f" · nota: {'; '.join(ocr)}"
        if warnings:
            line += f" · ATTENZIONE: {'; '.join(warnings)}"
    if card.get("kind") == INTERNAL:
        line += " · RISERVATO: usalo per i fatti, non citarlo né produrlo negli atti"
    if precedent:
        line += card_note(precedent)
    if new:
        line += " [allegato ora]"
    if not short and card.get("incipit"):
        line += f"\n   inizio: «{card['incipit'][:INCIPIT_SHOWN]}…»"
    return line


def _chunks(text: str) -> list[str]:
    out: list[str] = []
    current = ""
    for paragraph in re.split(r"\n(?=\S)", text):
        while len(paragraph) > CHUNK_CHARS:
            cut = paragraph.rfind(". ", 0, CHUNK_CHARS) + 1 or paragraph.rfind(" ", 0, CHUNK_CHARS) + 1 or CHUNK_CHARS
            if current:
                out.append(current)
                current = ""
            out.append(paragraph[:cut].strip())
            paragraph = paragraph[cut:].strip()
        if current and len(current) + len(paragraph) + 1 > CHUNK_CHARS:
            out.append(current)
            current = ""
        current = f"{current}\n{paragraph}" if current else paragraph
    if current.strip():
        out.append(current)
    return [c for c in out if c.strip()]


_NOISE = re.compile(r"\b(?:allegat\w*|document\w*|file|pdf|docx|fascicol\w*|carte|leggi|legg\w+|analizz\w*|riassum\w*|"
                    r"esamin\w*|redig\w*|scriv\w*|prepar\w*|bozza|controlla\w*|verifica\w*|guarda\w*|base|questo|"
                    r"questa|questi|queste|sopra|sotto)\b", re.IGNORECASE)
_READ_ALL = re.compile(r"\b(?:analizz|riassum|sintes|esamin|leggi|valut|cosa\s+(?:ne\s+pensi|dice|dicono|contien)|"
                       r"di\s+cosa\s+tratta|allegat)", re.IGNORECASE)
_FIGURE = re.compile(r"\d[\d./,]*\d|\d")
_WORD = re.compile(r"[a-zà-ÿ]{4,}")
_NORM_NUMBER = re.compile(r"(?i)\b(?:artt?\.?|articol[oi]|comm[ai]|co\.|lett\.)\s*(?:\d+\w*\s*(?:,|e)\s*)*$")


def _words(text: str) -> set[str]:
    """The words of at least four letters, lower case: what a name or a request is matched on."""
    return set(_WORD.findall(text.lower()))


def _kind_of(row: sqlite3.Row) -> str:
    return _card_data(row)["kind"]


def _card_data(row: sqlite3.Row) -> dict[str, Any]:
    return json.loads(row["card"])


_AMOUNT = re.compile(r"(\d{1,3}(?:\.\d{3})+|[1-9]\d*|0)(?:,(\d+))?")


def _figures(query: str) -> list[tuple[str, str]]:
    """The figures a query names, each as the digits every way of writing it holds and the pattern of all of them,
    bounded so that no figure is found inside a longer one: 27950 finds 27.950,00 and 1.250,00 finds 1.250 but never
    11.250,00; a date finds itself in figures (/ . -), in words and as data; a docket or a code is found as written.
    The number of an article or a clause is no figure to look for."""
    found: list[tuple[str, str]] = []
    for m in DATE.finditer(query):
        if (day := parse_date(m)) is not None:
            found.append((str(day.year), date_pattern(day)))
    rest = DATE.sub(" ", query)
    for m in _FIGURE.finditer(rest):
        token = m.group(0).rstrip(".,")
        if len(re.sub(r"\D", "", token)) < 3 or _NORM_NUMBER.search(rest[:m.start()]):
            continue
        if amount := _AMOUNT.fullmatch(token):
            whole, cents = amount[1].replace(".", ""), (amount[2] or "").rstrip("0")
            tail = rf",{cents}0*" if cents else r"(?:,0+)?"
            found.append((whole[-3:], rf"(?<![\d.,]){whole_pattern(int(whole) * 100)}{tail}(?!\d|[.,]\d)"))
        else:
            found.append((token, rf"(?<![\d./]){re.escape(token)}(?![\d/]|[.,]\d)"))
    return list(dict.fromkeys(found))


@functools.lru_cache(maxsize=256)
def _pattern(source: str) -> re.Pattern[str]:
    return re.compile(source, re.IGNORECASE)


def _finds(source: str, text: str | None) -> bool:
    """Whether `text` writes the figure of pattern `source`: SQLite's figure(), the bounded search `_figures` asks."""
    return _pattern(source).search(text or "") is not None


def _resolve(docs: list[sqlite3.Row], ref: str) -> list[sqlite3.Row]:
    """The documents a reference names: the file name, its number in the case file, or words of the name."""
    ref = (ref or "").strip().lower()
    if not ref:
        return []
    if m := re.fullmatch(r"(?:doc(?:umento)?\.?\s*|n\.?\s*|#)?(\d{1,3})", ref):
        return [d for d in docs if d["number"] == int(m[1])]
    exact = [d for d in docs if d["name"].lower() == ref]
    if exact:
        return exact
    partial = [d for d in docs if ref in d["name"].lower() or d["name"].lower().rsplit(".", 1)[0] in ref]
    if partial:
        return partial
    words = _words(ref)
    return [d for d in docs if words & _words(f"{d['name']} {_kind_of(d)}")]


def _named(docs: list[sqlite3.Row], prompt: str) -> list[sqlite3.Row]:
    """Documents the request points at: "la perizia", "il decreto", "contratto_fornitura.pdf"."""
    asked = _words(prompt)
    return [d for d in docs
            if (_words(d["name"].rsplit(".", 1)[0]) | _words(_kind_of(d)) - {"lettera", "atto"}) & asked]


class Store:
    """Every conversation's case file: <root>/<sha256(session)[:32]>/fascicolo.sqlite."""

    def __init__(self, root: str, ttl_days: int = 30) -> None:
        self.root = Path(root)
        self.ttl_s = ttl_days * 86400
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._stamped: dict[str, float] = {}

    @property
    def available(self) -> bool:
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            return os.access(self.root, os.W_OK)
        except OSError:
            return False

    def _dir(self, session: str) -> Path:
        return self.root / hashlib.sha256(session.encode()).hexdigest()[:32]

    def _lock(self, session: str) -> threading.Lock:
        return self._folder_lock(self._dir(session).name)

    def _folder_lock(self, name: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(name, threading.Lock())

    def _open(self, session: str, create: bool = False) -> sqlite3.Connection | None:
        path = self._dir(session) / "fascicolo.sqlite"
        if not path.exists():
            if not create:
                return None
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(path, timeout=30)
        db.row_factory = sqlite3.Row
        db.create_function("figure", 2, _finds, deterministic=True)
        db.executescript(_SCHEMA)
        if "removed" not in {r[1] for r in db.execute("PRAGMA table_info(docs)")}:
            db.execute("ALTER TABLE docs ADD COLUMN removed INTEGER NOT NULL DEFAULT 0")
        os.utime(path.parent)
        return db

    @contextmanager
    def _case(self, session: str, create: bool = False) -> Iterator[sqlite3.Connection | None]:
        """The session's case file for one operation, closed after it; None when it has none (and `create` is off)."""
        db = self._open(session, create)
        try:
            yield db
        finally:
            if db is not None:
                db.close()

    def _outline(self, db: sqlite3.Connection, doc_id: int) -> tuple[list[outline.Section], dict[int, str]]:
        """The sections of an attached decision and its pages ({page: text})."""
        pages = {r[0]: r[1] for r in db.execute("SELECT page, text FROM pages WHERE doc_id = ? AND text != '' "
                                                "ORDER BY page", (doc_id,))}
        return outline.sections(sorted(pages.items())), pages

    def outline(self, session: str, index: int) -> tuple[list[outline.Section], list[tuple[int, str]]]:
        """(sections, pages) of the attachment number `index`; ([], []) when there is none."""
        with self._case(session) as db:
            if db is None:
                return [], []
            found = [d for d in self._docs(db) if d["number"] == index]
            if not found:
                return [], []
            secs, pages = self._outline(db, found[0]["id"])
            return secs, sorted(pages.items())

    def _docs(self, db: sqlite3.Connection) -> list[sqlite3.Row]:
        """The documents in the case file, each with its `number`, the "doc. N" of the atti: numbered in the order
        the user gave them, not the order a parallel read finished in, and counting the removed ones."""
        return db.execute("SELECT id, sha, name, pages, chars, card, number FROM (SELECT *, ROW_NUMBER() OVER "
                          "(ORDER BY added, id) AS number FROM docs) WHERE NOT removed ORDER BY number").fetchall()

    def reserve(self, session: str, count: int = 1) -> list[float]:
        """`count` places at the end of the case file, strictly increasing and later than every document already in
        it and every place reserved before: the order of arrival, whatever the clock does (it steps back) and
        however many uploads and runs of one conversation interleave. A place is `added`."""
        if count < 1:
            return []
        with self._lock(session), self._case(session) as db:
            known = db.execute("SELECT max(added) FROM docs").fetchone()[0] if db is not None else None
            with self._guard:
                last = max(self._stamped.get(session, known or 0.0), known or 0.0)
                first = max(time.time(), last + STAMP_STEP_S)
                self._stamped[session] = first + (count - 1) * STAMP_STEP_S
        return [first + i * STAMP_STEP_S for i in range(count)]

    def _files(self, session: str) -> Path:
        """The originals of a case file, one file per content (`files/<sha256>`): never whole in memory, never twice."""
        return self._dir(session) / "files"

    def _spool(self, session: str) -> Path:
        """Files still arriving, or arrived and not yet read."""
        return self._dir(session) / "spool"

    def _room_for(self, name: str, size: int) -> None:
        """Refuses a file the disk could hold only by going under DISK_RESERVE_BYTES: one rule for every caller."""
        self.root.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.root).free - size < DISK_RESERVE_BYTES:
            raise AttachmentError(f"{name}: spazio insufficiente sul server per questo file; riprova più tardi")

    def _new_part(self, session: str) -> Path:
        """A new empty file in the session's spool. Called holding the session's lock."""
        spool = self._spool(session)
        spool.mkdir(parents=True, exist_ok=True, mode=0o700)
        part = spool / f"{uuid.uuid4().hex}.part"
        part.touch(mode=0o600, exist_ok=False)
        return part

    def begin_upload(self, session: str, name: str, mime: str, size: int) -> dict[str, Any]:
        """A file the app sends next, in chunks of at most UPLOAD_CHUNK_BYTES: its id, and what has arrived."""
        if not 1 <= size <= MAX_FILE_BYTES:
            raise AttachmentError(f"{name}: oltre {MAX_FILE_BYTES // _MB} MB")
        self._room_for(name, size)
        with self._lock(session), self._case(session, create=True):
            part = self._new_part(session)
            part.with_suffix(".json").write_text(json.dumps({"name": name, "mime": mime, "size": size}))
        return {"id": part.stem, "received": 0, "chunkBytes": UPLOAD_CHUNK_BYTES}

    def _upload(self, session: str, upload: str) -> tuple[Path, dict[str, Any]]:
        """The part and the description of an upload begun in this case file; LookupError for any other id."""
        if not re.fullmatch(r"[0-9a-f]{32}", upload):
            raise LookupError(upload)
        part = self._spool(session) / f"{upload}.part"
        try:
            return part, json.loads(part.with_suffix(".json").read_text())
        except (OSError, ValueError) as e:
            raise LookupError(upload) from e

    def upload_chunk(self, session: str, upload: str, offset: int, data: bytes) -> int:
        """Adds one chunk at `offset`, the end of what arrived; returns the bytes received. A chunk at another
        offset raises UploadOffset, so the app resumes from what arrived instead of corrupting the file."""
        with self._lock(session):
            part, meta = self._upload(session, upload)
            received = part.stat().st_size
            if offset != received:
                raise UploadOffset(received)
            if not data or len(data) > UPLOAD_CHUNK_BYTES or received + len(data) > meta["size"]:
                raise AttachmentError(f"{meta['name']}: parte del file non valida")
            with part.open("ab") as f:
                f.write(data)
            return received + len(data)

    def finish_upload(self, session: str, upload: str, added: float | None = None) -> dict[str, Any]:
        """Reads an upload whose every byte arrived into the case file, as `add` does. Returns its card."""
        with self._lock(session):
            part, meta = self._upload(session, upload)
            if part.stat().st_size != meta["size"]:
                raise AttachmentError(f"{meta['name']}: il file non è arrivato per intero")
            part.with_suffix(".json").unlink()
        return self.add_file(session, meta["name"], meta["mime"], part, added)

    def add(self, session: str, name: str, mime: str, data: bytes, added: float | None = None) -> dict[str, Any]:
        """Reads one file sent whole (the base64 routes) into the case file: written to disk, then read as
        `add_file` reads every file. Returns its card."""
        if not data:
            raise AttachmentError(f"{name}: file vuoto")
        if len(data) > MAX_FILE_BYTES:
            raise AttachmentError(f"{name}: oltre {MAX_FILE_BYTES // _MB} MB")
        added = self.reserve(session)[0] if added is None else added
        self._room_for(name, len(data))
        with self._lock(session), self._case(session, create=True):
            part = self._new_part(session)
            part.write_bytes(data)
        return self.add_file(session, name, mime, part, added)

    def add_file(self, session: str, name: str, mime: str, path: Path, added: float | None = None) -> dict[str, Any]:
        """Reads the file at `path`, which it takes over (moved into the case file, or deleted), into the case file;
        the same bytes twice are read once. Returns its card.
        `added` places it in the case file (files read together keep the order they were attached in, taken with
        `reserve`); without it the file goes last."""
        try:
            added = self.reserve(session)[0] if added is None else added
            size = path.stat().st_size
            if not size:
                raise AttachmentError(f"{name}: file vuoto")
            if size > MAX_FILE_BYTES:
                raise AttachmentError(f"{name}: oltre {MAX_FILE_BYTES // _MB} MB")
            sha = _file_sha(path)
            lease = uuid.uuid4().hex
            with self._lock(session), self._case(session, create=True) as db:
                assert db is not None
                if row := _doc_with_sha(db, sha):
                    self._keep(session, path, sha)
                    with db:
                        _alias(db, name, row["id"], added)
                        _link_upload(db, row["id"], sha)
                    previous = self._card_of(db, row["id"])
                    if not _retryable_ocr(previous):
                        return previous
                if row is None and db.execute("SELECT count(*) FROM docs WHERE NOT removed").fetchone()[0] >= MAX_DOCS:
                    raise AttachmentError(f"{name}: il fascicolo ha già {MAX_DOCS} documenti")
                original = self._keep(session, path, sha)
                with db:
                    db.execute("INSERT OR IGNORE INTO uploads VALUES(?,NULL,?,?,NULL,?)", (sha, name, mime, added))
                    db.execute("INSERT INTO ingestions VALUES(?,?,?)", (lease, sha, name))
        finally:
            path.unlink(missing_ok=True)
        try:
            extracted = extract_file(name, mime, original)
        except Exception:
            with self._lock(session), self._case(session) as db:
                if db is not None:
                    with db:
                        db.execute("DELETE FROM ingestions WHERE token=?", (lease,))
                    self._drop_unused(db, session, sha)
            raise
        card = _card(name, mime, extracted)
        card["coverage"] = extracted.coverage()
        text_sha = None
        with self._lock(session), self._case(session) as db:
            if db is None:
                raise AttachmentError(f"{name}: estrazione annullata dalla cancellazione del fascicolo")
            with db:
                if not db.execute("DELETE FROM ingestions WHERE token=?", (lease,)).rowcount:
                    self._drop_unused(db, session, sha)
                    raise AttachmentError(f"{name}: estrazione annullata dalla cancellazione dell'allegato")
                if row := _doc_with_sha(db, sha):
                    _alias(db, name, row["id"], added)
                    _link_upload(db, row["id"], sha)
                    if _retryable_ocr(self._card_of(db, row["id"])):
                        _drop_pages(db, row["id"])
                        db.execute("UPDATE docs SET text_sha=?,pages=?,chars=?,card=? WHERE id=?",
                                   (text_sha, len(extracted.pages), sum(map(len, extracted.pages)),
                                    json.dumps(card, ensure_ascii=False), row["id"]))
                        for number, text in enumerate(extracted.pages, 1):
                            _index_page(db, row["id"], number, text)
                        db.execute("DELETE FROM notes")
                    return self._card_of(db, row["id"])
                doc_id = db.execute(
                    "INSERT INTO docs(sha, text_sha, name, mime, pages, chars, card, added) VALUES(?,?,?,?,?,?,?,?)",
                    (sha, text_sha, _free_name(db, name), mime, len(extracted.pages), sum(map(len, extracted.pages)),
                     json.dumps(card, ensure_ascii=False), added)).lastrowid
                _link_upload(db, doc_id, sha)
                for number, text in enumerate(extracted.pages, 1):
                    _index_page(db, doc_id, number, text)
            return {**self._card_of(db, doc_id), "new": True}

    def _keep(self, session: str, path: Path, sha: str) -> Path:
        """The case file's copy of these bytes, `path` moved there unless it already holds them. Called holding the
        session's lock."""
        kept = self._files(session) / sha
        if not kept.exists():
            kept.parent.mkdir(exist_ok=True, mode=0o700)
            os.replace(path, kept)
        return kept

    def _drop_unused(self, db: sqlite3.Connection, session: str, sha: str | None) -> None:
        """Deletes the file of `sha` once no document, upload or reading refers to it."""
        if sha and not db.execute("SELECT 1 FROM docs WHERE sha = ? UNION SELECT 1 FROM uploads WHERE sha = ? "
                                  "UNION SELECT 1 FROM ingestions WHERE sha = ?", (sha, sha, sha)).fetchone():
            try:
                (self._files(session) / sha).unlink(missing_ok=True)
            except OSError:
                pass  # still open by a reading (Windows): it goes with the case file

    def _original(self, session: str, db: sqlite3.Connection, doc: sqlite3.Row) -> Path | bytes | None:
        """The bytes the user gave for a document: its file, or the copy a case file kept in the database before
        the files (rfc/051)."""
        kept = self._files(session) / doc["sha"]
        if kept.is_file():
            return kept
        row = (db.execute("SELECT data FROM uploads WHERE sha = ? AND data IS NOT NULL", (doc["sha"],)).fetchone()
               or db.execute("SELECT data FROM originals WHERE doc_id = ?", (doc["id"],)).fetchone())
        return bytes(row[0]) if row else None

    def _card_of(self, db: sqlite3.Connection, doc_id: int) -> dict[str, Any]:
        d = next(d for d in self._docs(db) if d["id"] == doc_id)
        index = d["number"]
        card = _card_data(d)
        return {"index": index, "name": d["name"], "sourceId": d["sha"],
                "pages": d["pages"], "chars": d["chars"], "kind": card["kind"],
                "court": card["court"], "rg": card["rg"], "amounts": card["amounts"], "notes": card["notes"],
                "coverage": card.get("coverage", {"complete": False, "status": "legacy_unknown"}),
                "readable": d["chars"] > 0, "line": _card_line(index, d["name"], d["pages"], card, False)}

    def delete(self, session: str, ref: str | None = None) -> int:
        """Removes the document with exactly this file name, or the whole case file. Returns how many went.

        Exact names only: the fuzzy `_resolve` is for the model's tools, where a wrong guess costs a re-read; here
        it would delete the wrong client documents, with no undo. A name the case file keeps as another copy of a
        document (`aliases`) removes only that name: the document stays for the chip that added it."""
        with self._lock(session):
            if ref is None:
                folder = self._dir(session)
                existed = folder.exists()
                shutil.rmtree(folder, ignore_errors=True)
                return int(existed)
            with self._case(session) as db:
                if db is None:
                    return 0
                gone = [d for d in self._docs(db) if d["name"] == ref]
                if not gone:
                    shas = {r[0] for r in db.execute("SELECT sha FROM uploads WHERE name = ? UNION "
                                                     "SELECT sha FROM ingestions WHERE name = ?", (ref, ref))}
                    with db:
                        cancelled = db.execute("DELETE FROM ingestions WHERE name=?", (ref,)).rowcount
                        pending = db.execute("DELETE FROM uploads WHERE name = ? AND doc_id IS NULL", (ref,)).rowcount
                        aliases = db.execute("DELETE FROM aliases WHERE name = ?", (ref,)).rowcount
                        if aliases:
                            db.execute("DELETE FROM uploads WHERE name = ?", (ref,))
                    for sha in shas:
                        self._drop_unused(db, session, sha)
                    return aliases or pending or int(bool(cancelled))
                with db:
                    for d in gone:
                        db.execute("DELETE FROM ingestions WHERE sha=? OR name=?", (d["sha"], ref))
                        _drop_pages(db, d["id"])
                        db.execute("DELETE FROM originals WHERE doc_id = ?", (d["id"],))
                        db.execute("DELETE FROM uploads WHERE doc_id = ?", (d["id"],))
                        db.execute("DELETE FROM aliases WHERE doc_id = ?", (d["id"],))
                        db.execute("UPDATE docs SET removed = 1, sha = NULL, text_sha = NULL, pages = 0, chars = 0 "
                                   "WHERE id = ?", (d["id"],))
                    db.execute("DELETE FROM notes")
                for d in gone:
                    self._drop_unused(db, session, d["sha"])
                return len(gone)

    def purge(self) -> int:
        """Case files unused for longer than the TTL are deleted."""
        if not self.root.exists():
            return 0
        cutoff = time.time() - self.ttl_s
        stale = time.time() - SPOOL_TTL_S
        removed = 0
        for folder in self.root.iterdir():
            try:
                with self._folder_lock(folder.name):
                    if folder.is_dir() and folder.stat().st_mtime < cutoff:
                        shutil.rmtree(folder)
                        removed += 1
                        continue
                    for part in (folder / "spool").glob("*.part"):
                        if part.stat().st_mtime < stale:
                            part.with_suffix(".json").unlink(missing_ok=True)
                            part.unlink(missing_ok=True)
            except OSError:
                continue
        return removed

    def citation(self, session: str, source_sha: str, page: int, *, quote: str = '',
                 start: int | None = None, end: int | None = None) -> dict:
        from ..kit.evidence import Evidence, EvidencePack, Origin

        with self._lock(session), self._case(session) as db:
            docs = [d for d in self._docs(db) if d['sha'] == source_sha] if db else []
            if len(docs) != 1:
                raise ValueError('source unavailable in this case')
            doc = docs[0]
            row = db.execute('SELECT text FROM pages WHERE doc_id=? AND page=?', (doc['id'], page)).fetchone()
            if row is None:
                raise ValueError('source page unavailable')
            source = Evidence.of(Origin.CASE_DOCUMENT, row['text'], document=doc['number'], name=doc['name'],
                                 page=page, scope=session, source_sha256=source_sha,
                                 voice=_voice(*self._outline(db, doc['id']), page, row['text']).strip(' ·'),
                                 unit_kind='extracted_page')
            pack = EvidencePack((source,), session)
            span = pack.quote(source.source_id, quote) if quote else pack.cite(source.source_id, start, end)
            result = pack.resolve(span.id)
            result['locator'] = {'source_sha256': source_sha, 'page': page}
            return result

    def _referenced(self, db: sqlite3.Connection, name: str) -> sqlite3.Row | None:
        """The live document an exact name, alias or `sha256:` identity names; never the model's fuzzy resolution."""
        if re.fullmatch(r"sha256:[a-f0-9]{64}", name):
            found = db.execute("SELECT * FROM docs WHERE NOT removed AND sha = ?", (name[7:],)).fetchall()
        else:
            found = db.execute("SELECT * FROM docs WHERE NOT removed AND (name = ? OR id IN "
                               "(SELECT doc_id FROM aliases WHERE name = ?))", (name, name)).fetchall()
        return found[0] if len(found) == 1 else None

    def source(self, session: str, name: str, page: int = 1) -> dict[str, Any] | None:
        """An exact, live case-file reference. Never use the model's fuzzy name resolution for navigation.

        Original PDFs keep the same page map as extraction. Older files and other formats expose extracted
        text instead; a text-duplicate alias always points to the canonical document and its own page map.
        """
        with self._lock(session), self._case(session) as db:
            row = self._referenced(db, name) if db is not None else None
            if row is None or not 1 <= page <= row["pages"]:
                return None
            pdf = _pdf_original(self._original(session, db, row))
            text = db.execute("SELECT text FROM pages WHERE doc_id = ? AND page = ?", (row["id"], page)).fetchone()
            return {"name": row["name"], "sourceId": row["sha"], "page": page, "pages": row["pages"],
                    "unit": _card_data(row).get("coverage", {}).get("unit", "page"),
                    "text": text[0] if text else "", "hasOriginal": pdf is not None}

    def original_pdf(self, session: str, name: str, page: int | None = None) -> Path | bytes | None:
        """The original PDF of a document: the file, or with `page` that page alone as a PDF of one page, so the
        app shows one page of a court file of gigabytes without downloading it. None when it has no PDF original."""
        import pypdfium2 as pdfium

        with self._lock(session), self._case(session) as db:
            row = self._referenced(db, name) if db is not None else None
            pdf = _pdf_original(self._original(session, db, row)) if row is not None else None
            if pdf is None or page is None:
                return pdf
            if not 1 <= page <= row["pages"]:
                return None
        out = io.BytesIO()
        with _PDFIUM:
            source = pdfium.PdfDocument(pdf if isinstance(pdf, bytes) else str(pdf))
            single = pdfium.PdfDocument.new()
            try:
                single.import_pages(source, [page - 1])
                single.save(out)
            finally:
                single.close()
                source.close()
        return out.getvalue()

    def cards(self, session: str) -> list[dict[str, Any]]:
        with self._case(session) as db:
            return [] if db is None else [self._card_of(db, d["id"]) for d in self._docs(db)]

    def aliases(self, session: str) -> dict[str, int]:
        """The other names a document was attached under, with its number: {"decreto.pdf.p7m": 1}."""
        with self._case(session) as db:
            if db is None:
                return {}
            index = {d["id"]: d["number"] for d in self._docs(db)}
            return {name: index[doc_id] for name, doc_id in db.execute("SELECT name, doc_id FROM aliases")
                    if doc_id in index}

    def names(self, session: str) -> set[str]:
        return {c["name"] for c in self.cards(session)}

    def text_of_kinds(self, session: str, kinds: tuple[str, ...]) -> str:
        """The text of the documents of these kinds ("decreto ingiuntivo", "relata di notifica"), newest first."""
        with self._case(session) as db:
            if db is None:
                return ""
            wanted = [d["id"] for d in reversed(self._docs(db)) if _kind_of(d) in kinds]
            return "\n".join(r[0] for doc_id in wanted for r in
                             db.execute("SELECT text FROM pages WHERE doc_id = ? ORDER BY page", (doc_id,)))

    def pages(self, session: str, numbers: set[int] | None = None) -> list[tuple[int, str, int, str]]:
        """Every page as (document number, name, page, text), for the analysis and the check of its quotes."""
        with self._case(session) as db:
            if db is None:
                return []
            index = {d["id"]: (d["number"], d["name"]) for d in self._docs(db)
                     if numbers is None or d["number"] in numbers}
            return sorted(((*index[doc_id], page, text) for doc_id in index for page, text in
                           db.execute("SELECT page, text FROM pages WHERE doc_id=? AND text != ''", (doc_id,))),
                          key=lambda p: (p[0], p[2]))

    def analysis_pages(self, session: str, passages: str, limit: int, *,
                       expected_sources: dict[str, str] | None = None) -> list[tuple[int, str, int, str]]:
        """Relevant pages first, then document openings; bounded before material enters Python memory."""
        from .provenance import PAGE_REFERENCE
        with self._case(session) as db:
            if db is None:
                return []
            if expected_sources is not None:
                db.execute("BEGIN")
            docs = self._docs(db)
            if expected_sources is not None and {d["name"]: d["sha"] for d in docs} != expected_sources:
                return []
            by_name = {d["name"]: d for d in docs}
            wanted = [(by_name[m[1].strip()], int(m[2])) for m in PAGE_REFERENCE.finditer(passages)
                      if m[1].strip() in by_name]
            wanted += [(d, 1) for d in docs]
            out, seen, used = [], set(), 0
            for d, page in wanted:
                key = (d["id"], page)
                if key in seen or used >= limit:
                    continue
                seen.add(key)
                row = db.execute("SELECT substr(text,1,?) FROM pages WHERE doc_id=? AND page=?",
                                 (limit-used, *key)).fetchone()
                if row and row[0]:
                    out.append((d["number"], d["name"], page, row[0]))
                    used += len(row[0])
            for d in docs:
                if used >= limit:
                    break
                for page, body in db.execute("SELECT page,substr(text,1,?) FROM pages WHERE doc_id=? ORDER BY page",
                                             (limit-used, d["id"])):
                    if (d["id"], page) in seen:
                        continue
                    body = body[:limit-used]
                    out.append((d["number"], d["name"], page, body))
                    used += len(body)
                    if used >= limit:
                        break
            return out

    def document_heads(self, session: str, query: str = "") -> dict[int, str]:
        """Bounded document-level routing, supplemented by relevant passages across the whole document."""
        with self._case(session) as db:
            if db is None:
                return {}
            out = {}
            for d in self._docs(db):
                head = db.execute("SELECT substr(text,1,4000) FROM pages WHERE doc_id=? ORDER BY page LIMIT 1",
                                  (d["id"],)).fetchone()
                hits = self._search(db, query, [d["id"]], 2) if query else []
                out[d["number"]] = (head[0] if head else "") + "\n" + "\n".join(r["text"] for r in hits)
            return out

    def cited_pages(self, session: str, text: str) -> list[tuple[int, str, int, str]]:
        """Load only explicitly cited documents/pages, irrespective of their position in the corpus."""
        from .provenance import DOCUMENT_REFERENCE, PAGE_REFERENCE
        with self._case(session) as db:
            if db is None:
                return []
            docs = self._docs(db)
            selected: dict[int, set[int] | None] = {}
            refs = [(m[1], int(m[2]), int(m[3] or m[2])) for m in PAGE_REFERENCE.finditer(text)]
            whole = [m[1] for m in DOCUMENT_REFERENCE.finditer(text)]
            whole += re.findall(r"(?i)\bdoc\.\s*(\d+)", text)
            aliases = dict(db.execute("SELECT name,doc_id FROM aliases"))
            def resolve(ref):
                return [d for d in docs if d["name"].casefold() == ref.casefold() or
                        str(d["number"]) == ref or aliases.get(ref) == d["id"]]
            for ref in whole:
                for d in resolve(ref):
                    selected[d["id"]] = None
            for ref, first, last in refs:
                for d in resolve(ref):
                    if d["id"] not in selected:
                        selected[d["id"]] = set()
                    if selected[d["id"]] is not None:
                        selected[d["id"]].update(range(max(1, first), min(last, d["pages"])+1))
            out = []
            for d in docs:
                if d["id"] not in selected:
                    continue
                wanted = selected[d["id"]]
                if wanted is not None and not wanted:
                    continue
                suffix = "" if wanted is None else " AND page IN (" + ",".join("?" for _ in wanted) + ")"
                rows = db.execute("SELECT page,text FROM pages WHERE doc_id=?"+suffix+" ORDER BY page",
                                  (d["id"], *(sorted(wanted) if wanted is not None else [])))
                out.extend((d["number"], d["name"], page, body) for page, body in rows)
            return out

    def review_coverage(self, session: str, supplied: dict[tuple[int, int], list[str]]) -> tuple[bool, int]:
        """Current-run coverage only. Historical delivery is not retained semantic understanding."""
        missing = 0
        with self._case(session) as db:
            docs = self._docs(db) if db is not None else []
            for d in docs:
                coverage = _card_data(d).get("coverage", {})
                missing += coverage.get("omitted", 0)
                missing += int(coverage.get("unextracted_content", False))
                quality = {p["page"]: p for p in coverage.get("pages", [])}
                for page, body in db.execute("SELECT page,text FROM pages WHERE doc_id=?", (d["id"],)):
                    good = quality.get(page, {}).get("status") == "read"
                    from .coverage import delivered_intervals, full
                    if not good or not full(body, delivered_intervals(body, supplied.get((d["number"], page), []))):
                        missing += 1
                if not coverage:
                    missing += 1
            return bool(docs) and missing == 0, missing

    def record_delivery(self, session: str, supplied: dict[tuple[int, int], list[str]]) -> None:
        """Persist versioned intervals without copying text; previous coverage never authorizes a new claim."""
        from .coverage import delivered_intervals, merge
        if not supplied:
            return
        with self._lock(session), self._case(session) as db:
            if db is None:
                return
            docs = {d["number"]: d for d in self._docs(db)}
            with db:
                for (number, page), fragments in supplied.items():
                    if number not in docs:
                        continue
                    d = docs[number]
                    row = db.execute("SELECT text FROM pages WHERE doc_id=? AND page=?", (d["id"], page)).fetchone()
                    if row is None:
                        continue
                    body = row[0].strip()
                    intervals = delivered_intervals(body, fragments)
                    if not intervals:
                        continue
                    digest = hashlib.sha256(body.encode()).hexdigest()
                    key = (d["sha"], page, digest)
                    old = db.execute("SELECT intervals FROM deliveries WHERE sha=? AND page=? AND page_sha=?", key).fetchone()
                    intervals = merge(intervals + (json.loads(old[0]) if old else []))
                    db.execute("INSERT OR REPLACE INTO deliveries VALUES(?,?,?,?,?)", (*key, json.dumps(intervals), time.time()))

    def page_samples(self, session: str, limit: int = 6, chars: int = 450) -> tuple[list[tuple[int, str, int, str]], int]:
        """Bounded head/tail samples and the actual readable-page count; never load the whole case for admission."""
        if not 1 <= limit <= 12 or not 2 <= chars <= 2000:
            raise ValueError("invalid page sample budget")
        with self._lock(session), self._case(session) as db:
            if db is None:
                return [], 0
            index = {d["id"]: (d["number"], d["name"]) for d in self._docs(db)}
            source = " FROM pages p JOIN docs d ON d.id=p.doc_id WHERE NOT d.removed AND p.text != ''"
            total = db.execute("SELECT count(*)" + source).fetchone()[0]
            selection = ("SELECT p.doc_id, p.page, CASE WHEN length(p.text) > ? THEN "
                         "substr(p.text,1,?) || char(10) || '[CAMPIONE INCOMPLETO]' || char(10) || "
                         "substr(p.text,-?) ELSE p.text END" + source)
            rows = []
            for order, count in (("ASC", (limit + 1) // 2), ("DESC", limit // 2)):
                rows.extend(db.execute(selection + f" ORDER BY d.added {order}, d.id {order}, p.page {order} LIMIT ?",
                                       (chars, chars // 2, chars - chars // 2, count)))
            unique = {(*index[r[0]], r[1]): r[2] for r in rows}
            return [(*key, text) for key, text in sorted(unique.items())], total

    def note(self, session: str, key: str) -> Any:
        """A note derived from the case file and kept with it, or None."""
        with self._case(session) as db:
            if db is None:
                return None
            row = db.execute("SELECT data FROM notes WHERE key = ?", (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def save_note(self, session: str, key: str, data: Any, *, create: bool = False) -> None:
        """Keeps `data` under `key`; in a conversation with no case file yet only when `create`."""
        with self._lock(session), self._case(session, create) as db:
            if db is None:
                return
            with db:
                db.execute("INSERT OR REPLACE INTO notes(key, data) VALUES(?, ?)",
                           (key, json.dumps(data, ensure_ascii=False)))

    def evidence(self, session: str, exclude: frozenset[int] = frozenset()) -> str:
        """Case pages for fact checks, excluding decisions cited as precedents of other proceedings."""
        with self._case(session) as db:
            if db is None:
                return ""
            docs = self._docs(db)
            active = {d["id"] for d in docs}
            excluded = {d["id"] for d in docs if d["number"] in exclude}
            out: list[str] = []
            for doc_id, text in db.execute("SELECT doc_id, text FROM pages ORDER BY doc_id, page"):
                if doc_id not in active or doc_id in excluded:
                    continue
                out.append(text)
            return "\n".join(out)

    def _search(self, db: sqlite3.Connection, query: str, doc_ids: list[int] | None, limit: int) -> list[sqlite3.Row]:
        rows: list[sqlite3.Row] = []
        where = f" AND c.doc_id IN ({','.join('?' * len(doc_ids))})" if doc_ids else ""
        for digits, pattern in _figures(query):  # the digits narrow the chunks the pattern is tried on
            rows += db.execute(f"SELECT c.id, c.doc_id, c.page, c.text, NULL AS bm25, 1 AS exact "
                               f"FROM chunks c WHERE instr(c.text, ?) > 0 AND figure(?, c.text){where} "
                               "LIMIT ?", (digits, pattern, *(doc_ids or []), limit)).fetchall()
        match = fts_query(_NOISE.sub(" ", query), ITALIAN_STOPWORDS | REQUEST_WORDS, VERB_NOUNS)
        if match:
            rows += db.execute(
                "SELECT c.id, c.doc_id, c.page, c.text, bm25(chunks_fts) AS bm25, 0 AS exact "
                "FROM chunks_fts f JOIN chunks c ON c.id = f.rowid "
                f"WHERE chunks_fts MATCH ?{where} ORDER BY bm25(chunks_fts) LIMIT ?",
                (match, *(doc_ids or []), limit)).fetchall()
        seen: set[int] = set()
        return [r for r in rows if r["id"] not in seen and not seen.add(r["id"])]

    def _court_rows(self, db: sqlite3.Connection, prompt: str,
                    voiced: dict[int, tuple[list[outline.Section], dict[int, str]]]) -> list[sqlite3.Row]:
        """A precedent: what its Court says first. Its "Fatto" retells the charges and the parties' grounds in the
        very words of the request, and outranks the reasons.
        Its passages by the request's words (bm25) and its pages by the request's rarest words and the words that
        decide (the matrix's order), fused: on Cass. SU 38343/2014 the words alone put first p. 52, where the Court
        retells the evidence on fire prevention, before the reasons of p. 64."""
        court: list[sqlite3.Row] = []
        for doc_id, (secs, pages) in voiced.items():
            if (decides := outline.court_pages(secs, sorted(pages.items()))):
                found = [r for r in self._search(db, prompt, [doc_id], COURT_CANDIDATES) if r["page"] in decides]
                order = {p: i for i, p in enumerate(p for p in ranked(sorted(pages.items()), prompt)
                                                    if p in decides)}
                fused = {r["id"]: 1 / (10 + i) + 1 / (10 + order.get(r["page"], len(order)))
                         for i, r in enumerate(found)}
                court += sorted(found, key=lambda r: -fused[r["id"]])[:COURT_HITS]
        return court

    def context(self, session: str, prompt: str, new: set[str], budget: int = CONTEXT_BUDGET,
                precedents: dict[int, str] | None = None, *, whole: int = FULL_TEXT_CHARS,
                only: frozenset[int] = frozenset()) -> tuple[str, str]:
        """The FASCICOLO block of the user message and, apart, the passages it quotes. ("", "") when empty.
        `precedents`: the attached decisions of another trial, by number, with how to cite them. The text is given
        whole up to `whole` characters: of the documents numbered in `only`, or of all of them; past it, the passages
        the request needs, searched first in those documents."""
        precedents = precedents or {}
        with self._case(session) as db:
            if db is None:
                return "", ""
            docs = self._docs(db)
            if not docs:
                return "", ""
            names = {d["id"]: d["name"] for d in docs}
            cards = [_card_data(d) for d in docs]
            named = [d["id"] for d in docs if d["number"] in only] or [d["id"] for d in _named(docs, prompt)]
            numbered = {d["number"]: d["id"] for d in docs}
            voiced = {numbered[i]: self._outline(db, numbered[i]) for i in precedents if i in numbered}
            voiced = {k: v for k, v in voiced.items() if v[0]}
            maps = "\n\n".join(outline.map_note(precedents[i], v[0], sorted(v[1].items()), prompt,
                                                 min(MAP_CHARS, budget // 4))
                                for i in precedents if i in numbered and (v := voiced.get(numbered[i])))
            card_room = budget // 3
            lines = [_card_line(d["number"], d["name"], d["pages"], c, d["name"] in new,
                                precedent=precedents.get(d["number"], ""))
                     for d, c in zip(docs, cards, strict=True)]
            if sum(map(len, lines)) > card_room:
                lines = [_card_line(d["number"], d["name"], d["pages"], c, d["name"] in new, short=True,
                                    precedent=precedents.get(d["number"], ""))
                         for d, c in zip(docs, cards, strict=True)]
            keep = [d["name"] in new or d["id"] in named for d in docs]
            shown = list(range(len(docs)))
            while sum(len(lines[i]) for i in shown) > card_room and len(shown) > 1:
                shown.remove(next((i for i in shown if not keep[i]), shown[0]))
            lines = [lines[i] for i in shown]
            if len(lines) < len(docs):
                lines.append(f"(… e altri {len(docs) - len(lines)} documenti: cercali con cerca_negli_allegati)")
            room = budget - sum(map(len, lines)) - len(maps)
            focus = [i for i, d in enumerate(docs) if d["number"] in only] or list(range(len(docs)))
            chosen: list[tuple[int, int, str]] = []
            complete = False
            if sum(docs[i]["chars"] for i in focus) <= min(whole, room):
                ids = [docs[i]["id"] for i in focus]
                chosen = [(r["doc_id"], r["page"], r["text"]) for r in db.execute(
                    f"SELECT doc_id, page, text FROM pages WHERE text != '' AND doc_id IN ({','.join('?' * len(ids))}) "
                    "ORDER BY doc_id, page", ids)]
                complete = all(cards[i].get("coverage", {}).get("complete") for i in focus)
                label = ((WHOLE_CASE_FILE if len(focus) == len(docs) else "TESTO COMPLETO DEI DOCUMENTI DEL COMPITO")
                         if complete
                         else "TESTO ESTRATTO DISPONIBILE; completezza non garantita: consulta copertura_fascicolo")
            else:
                label = "PASSI DEGLI ALLEGATI PERTINENTI ALLA RICHIESTA (il resto con cerca_negli_allegati / leggi_allegato)"
                fresh = [d["id"] for d in docs if d["name"] in new]
                rows = (self._search(db, prompt, named, NAMED_HITS) if named else []) + \
                    self._search(db, prompt, None, ANY_HITS)
                rows = self._court_rows(db, prompt, voiced) + rows
                if _READ_ALL.search(prompt) or len(rows) < 3:
                    focus = named or fresh or [d["id"] for d in docs]
                    openings = [db.execute("SELECT c.id, c.doc_id, c.page, c.text FROM chunks c WHERE c.doc_id = ? "
                                           "ORDER BY c.id LIMIT 2", (doc_id,)).fetchall() for doc_id in focus]
                    rows = rows + [r for pair in openings for r in pair[:1]] + [r for pair in openings for r in pair[1:]]
                used = 0
                picked: set[int] = set()
                for r in rows:
                    if r["id"] in picked:
                        continue
                    if used + len(r["text"]) + PASSAGE_OVERHEAD > room:
                        continue
                    picked.add(r["id"])
                    chosen.append((r["doc_id"], r["page"], r["text"]))
                    used += len(r["text"]) + PASSAGE_OVERHEAD
                order = {d["id"]: i for i, d in enumerate(docs)}
                chosen.sort(key=lambda c: (order[c[0]], c[1]))
            passages = "\n\n".join(
                render_passage(names[doc_id], page, text, _voice(*voiced[doc_id], page, text) if doc_id in voiced else "")
                for doc_id, page, text in chosen)
            head = (f"FASCICOLO DELLA CONVERSAZIONE ({len(docs)} documenti allegati dall'avvocato; sono la base dei fatti"
                    + (", tranne i PRECEDENTI di altri processi" if precedents else "")
                    + f". {CASE_FILE_REMINDER}):")
            block = head + "\n" + "\n".join(lines)
            supplied = {(doc_id, page) for doc_id, page, _ in chosen}
            indexed = sum(d["pages"] for d in docs)
            block += (f"\nCopertura di questo contesto: testo completo di {len(supplied)} delle {indexed} unità "
                      "indicizzate." if complete else
                      f"\nCopertura di questo contesto: passaggi da {len(supplied)} delle {indexed} unità indicizzate. "
                      "Un passaggio non equivale alla pagina completa. Qualità e omissioni: copertura_fascicolo.")
            if maps:
                block += f"\n\n{maps}"
            if passages:
                block += f"\n\n{label}:\n{passages}"
            return block, passages

    def coverage_tool(self, session: str, ref: str = "", supplied: dict[int, set[int]] | None = None) -> dict[str, Any]:
        """Extraction coverage is not a claim that the model has examined the content."""
        with self._case(session) as db:
            docs = self._docs(db) if db is not None else []
            found = _resolve(docs, ref) if ref else docs
            if not found:
                return {"ok": False, "summary": "Nessun documento corrispondente nel fascicolo."}
            lines = []
            for d in found:
                coverage = _card_data(d).get("coverage")
                if not coverage:
                    lines.append(f"{d['name']}: qualità dell'estrazione precedente non registrata.")
                    continue
                issues = [p["page"] for p in coverage["pages"] if p["status"] != "read"]
                low = [p["page"] for p in coverage["pages"]
                       if p.get("confidence") is not None and p["confidence"] < ocr.LOW_CONFIDENCE]
                lines.append(f"{d['name']}: {coverage['indexed']}/{coverage['total']} unità indicizzate "
                             f"({coverage['unit']}); omesse: {coverage['omitted']}; "
                             f"da verificare sull'originale: {issues}; OCR debole: {low}.")
                if objects := [_OBJECTS.get(kind, kind) for kind in coverage.get("omitted_objects", [])]:
                    lines.append(f"{d['name']}: contenuto non testuale non trascritto ({', '.join(objects)}): "
                                 "consultare l'originale.")
                if supplied is not None:
                    seen = supplied.get(d["number"], set())
                    missing = [n for n in range(1, d["pages"]+1) if n not in seen]
                    lines.append(f"Nessun passaggio fornito in questo turno dalle unità: {missing}. "
                                 "Le altre unità possono essere state fornite solo parzialmente.")
            listing = "\n".join(lines)
            if len(listing) > READ_BUDGET:
                listing = listing[:READ_BUDGET] + "\nMappa parziale: ripeti indicando un singolo allegato."
            return {"ok": True, "summary": "COPERTURA DELL'ESTRAZIONE, non dell'esame giuridico. "
                    "Un risultato di ricerca è solo un passaggio: usa leggi_allegato per esaminare le altre parti.\n"
                    + listing}

    def reprocess_tool(self, session: str, ref: str, pages: str) -> dict[str, Any]:
        """Explicit, bounded OCR reinspection; changes derived text, never the original evidence."""
        with self._lock(session), self._case(session) as db:
            found = _resolve(self._docs(db), ref) if db is not None else []
            if len(found) != 1:
                return {"ok": False, "summary": "Indica un singolo PDF da riesaminare."}
            d = found[0]
            pdf = _ocr_original(self._original(session, db, d))
            wanted = _pages(pages, d["pages"]) if pages else []
            if pdf is None or not wanted or len(wanted) > 10:
                return {"ok": False, "summary": "Riesame disponibile per PDF e TIFF originali, da 1 a 10 pagine "
                        "indicate per chiamata."}
        extracted = _ocr_pages(pdf, d["pages"], wanted)
        if not self._write_ocr(session, d["id"], d["sha"], extracted, wanted, outcomes=False):
            return {"ok": False, "summary": "Documento rimosso durante il riesame."}
        success = sum(extracted.quality[n-1].get("status") in _OCR_TEXT for n in wanted)
        return {"ok": success > 0, "summary": f"Riesaminate {success}/{len(wanted)} pagine. "
                "Leggi nuovamente i passaggi con leggi_allegato; controlla copertura_fascicolo."}

    def pending_ocr(self, session: str) -> list[str]:
        """The documents whose scanned pages the OCR deadline left for the background, by sha."""
        if not ocr_available():
            return []
        with self._case(session) as db:
            return [] if db is None else [d["sha"] for d in self._docs(db) if _ocr_left(_card_data(d))]

    def continue_ocr(self, session: str, sha: str) -> bool:
        """Reads the next OCR_BATCH_PAGES scanned pages the deadline left unread, in the background, into a document
        still there with the same bytes; True while pages are left and the batch reached some, so a batch that ran out
        of time on its first page stops the background instead of repeating forever."""
        with self._lock(session), self._case(session) as db:
            doc = db.execute("SELECT * FROM docs WHERE sha = ? AND NOT removed", (sha,)).fetchone() if db else None
            left = _ocr_left(_card_data(doc)) if doc is not None else []
            pdf = _ocr_original(self._original(session, db, doc)) if left else None
            if pdf is None or not ocr_available():
                return False
        batch = left[:OCR_BATCH_PAGES]
        extracted = _ocr_pages(pdf, doc["pages"], batch)
        reached = any(extracted.quality[n-1] for n in batch)
        return self._write_ocr(session, doc["id"], sha, extracted, batch, outcomes=True) and reached and \
            len(left) > len(batch)

    def _write_ocr(self, session: str, doc_id: int, sha: str, extracted: Extracted, numbers: list[int], *,
                   outcomes: bool) -> bool:
        """Writes the OCR of the pages `numbers` into a document still there with the same bytes: the text of every
        page read, whole or with words missing, unless the page holds a reading more whole (`_replaces`); with
        `outcomes`, also what the OCR said of a page still unread that gave no text, so the background never tries it
        again. False when the document went meanwhile."""
        with self._lock(session), self._case(session) as db:
            live = db.execute("SELECT * FROM docs WHERE id=? AND sha=? AND NOT removed", (doc_id, sha)).fetchone() \
                if db is not None else None
            if live is None:
                return False
            card = _card_data(live)
            quality = {p["page"]: p for p in card.get("coverage", {}).get("pages", [])}
            with db:
                for n in numbers:
                    q, held = extracted.quality[n-1], quality.get(n, {})
                    if _replaces(q, held):
                        for cid, body in db.execute("SELECT id,text FROM chunks WHERE doc_id=? AND page=?", (doc_id, n)):
                            db.execute("INSERT INTO chunks_fts(chunks_fts,rowid,text) VALUES('delete',?,?)", (cid, body))
                        db.execute("DELETE FROM chunks WHERE doc_id=? AND page=?", (doc_id, n))
                        db.execute("DELETE FROM pages WHERE doc_id=? AND page=?", (doc_id, n))
                        _index_page(db, doc_id, n, extracted.pages[n-1])
                    elif not (outcomes and q and held.get("status") == "unread"):
                        continue
                    quality[n] = q
                c = card.get("coverage", {})
                c.update(pages=[quality[n] for n in sorted(quality)], complete=len(quality) == c.get("total", -1) and
                         all(q.get("status") == "read" for q in quality.values()))
                card["coverage"] = c
                card["notes"] = _ocr_notes(card.get("notes", []), c["pages"])
                db.execute("UPDATE docs SET card=?,chars=(SELECT sum(length(text)) FROM pages WHERE doc_id=?) WHERE id=?",
                           (json.dumps(card, ensure_ascii=False), doc_id, doc_id))
                db.execute("DELETE FROM notes")
        return True

    def search_tool(self, session: str, query: str, ref: str = "") -> dict[str, Any]:
        from .case_retrieval import CaseProvider

        with self._case(session) as db:
            if db is None:
                return {"ok": False, "summary": "Questa conversazione non ha allegati."}
            docs = self._docs(db)
            names = {d["id"]: d["name"] for d in docs}
            listing = "; ".join(f"{d['number']}. {d['name']}" for d in docs)
            scope = _resolve(docs, ref) if ref else None
            if ref and not scope:
                return {"ok": False, "summary": f"Allegato «{ref}» non trovato. Documenti: {listing}."}
            if not (query or "").strip():
                return {"ok": False, "summary": "query vuota: scrivi le parole, il nome o l'importo da cercare."}
            result = CaseProvider(self, session, doc_ids=[d['id'] for d in (scope or docs)]).retrieve(
                query, limit=TOOL_HITS)
            rows = [{'doc_id': c.locator['document_id'], 'page': c.locator['page'], 'text': c.text}
                    for c in result.items]
            out: list[str] = []
            used = 0
            voiced: dict[int, tuple[list[outline.Section], dict[int, str]]] = {}
            for r in rows:
                if r["doc_id"] not in voiced:
                    voiced[r["doc_id"]] = self._outline(db, r["doc_id"])
                text = render_passage(names[r["doc_id"]], r["page"], r["text"],
                                      _voice(*voiced[r["doc_id"]], r["page"], r["text"]))
                if used + len(text) > SEARCH_BUDGET:
                    break
                out.append(text)
                used += len(text)
            if not out:
                return {"ok": True, "summary": f"Nessun passo trovato per «{query}». Documenti: {listing}. Prova altre "
                                               "parole o leggi le pagine con leggi_allegato.",
                        "retrieval": result.record()}
            return {"ok": True, "summary": f"{len(out)} passi trovati:\n\n" + "\n\n".join(out),
                    "retrieval": result.record()}

    def read_tool(self, session: str, ref: str = "", pages: str = "", offset: int = 0) -> dict[str, Any]:
        with self._case(session) as db:
            if db is None:
                return {"ok": False, "summary": "Questa conversazione non ha allegati."}
            docs = self._docs(db)
            listing = "; ".join(f"{d['number']}. {d['name']} ({d['pages']} p.)" for d in docs)
            found = _resolve(docs, ref) if ref else (docs if len(docs) == 1 else [])
            if len(found) != 1:
                what = "Indica quale allegato leggere" if not found else f"«{ref}» corrisponde a più allegati"
                return {"ok": False, "summary": f"{what} (nome o numero). Documenti: {listing}."}
            d = found[0]
            wanted = _pages(pages, d["pages"])
            secs, _ = self._outline(db, d["id"])
            out: list[str] = []
            used = 0
            last = 0
            continuation = ""
            for number in wanted:
                row = db.execute("SELECT text FROM pages WHERE doc_id = ? AND page = ?", (d["id"], number)).fetchone()
                body = (row[0] if row else "") or ""
                if offset and not out:
                    body = body[max(0, offset):]
                voice = f" · {outline.passage_label(secs, number, body)}" if secs else ""
                text = render_passage(d["name"], number, body or "(pagina senza testo leggibile)", voice)
                if out and used + len(text) > READ_BUDGET:
                    break
                out.append(text[:READ_BUDGET])
                if len(text) > READ_BUDGET:
                    next_offset = max(0, offset) + max(0, READ_BUDGET - (len(text)-len(body)))
                    continuation = f'\nPagina {number} PARZIALE: continua con pagine="{number}", offset={next_offset}.'
                used += len(text)
                last = number
            more = [n for n in wanted if n > last]
            tail = f"\n\n(Continua con pagine: \"{more[0]}-{more[-1]}\".)" if more else ""
            if not more and last < d["pages"] and not pages:
                tail = f"\n\n(Il documento ha {d['pages']} pagine: leggi le successive con pagine: \"{last + 1}-{d['pages']}\".)"
            return {"ok": True, "summary": f"{d['name']} - {d['pages']} pagine:\n\n" + "\n\n".join(out) + continuation + tail}

    def tables(self, session: str, ref: str) -> tuple[str, list[list[list[str]]]]:
        """The name and the tables of one .docx of the case file, read again from the bytes uploaded (rfc/047): no
        table is stored, so a case file uploaded before needs nothing. LookupError says, to the model, why not."""
        with self._case(session) as db:
            if db is None:
                raise LookupError("Questa conversazione non ha allegati.")
            docs = self._docs(db)
            found = _resolve(docs, ref)
            if len(found) != 1:
                listing = "; ".join(f"{d['number']}. {d['name']}" for d in docs)
                what = f"«{ref}» corrisponde a più allegati" if found else f"Allegato «{ref}» non trovato"
                raise LookupError(f"{what}. Documenti: {listing}.")
            name = found[0]["name"]
            original = self._original(session, db, found[0])
        if isinstance(original, Path):
            original = original.read_bytes() if original.stat().st_size <= MAX_READ_BYTES else None
        try:
            return name, formats.docx_tables(original) if original else []
        except Problem:
            return name, []


def _voice(sections: list[outline.Section], pages: dict[int, str], page: int, text: str) -> str:
    """" · who speaks" for a passage of a document with a map of voices, else nothing."""
    if not sections:
        return ""
    at = max(0, (pages.get(page) or "").find(text[:ANCHOR_CHARS]))
    return f" · {outline.passage_label(sections, page, text, at)}"


def _doc_with_sha(db: sqlite3.Connection, sha: str) -> sqlite3.Row | None:
    return db.execute("SELECT id FROM docs WHERE sha = ?", (sha,)).fetchone()


def _ocr_left(card: dict[str, Any]) -> list[int]:
    """The scanned pages of a document the OCR has not reached yet; none the background can reach in a document read
    out of another file (`Extracted.resumable`)."""
    coverage = card.get("coverage", {})
    return [] if coverage.get("resumable") is False else [
        p["page"] for p in coverage.get("pages", []) if p.get("method") == "ocr" and p.get("status") == "unread"]


def _ocr_pages(original: Path | bytes, count: int, numbers: list[int]) -> Extracted:
    """The OCR of the pages `numbers` of a PDF, or of a TIFF of several pages (`_ocr_original`), of `count` pages
    within OCR_DOCUMENT_SECONDS; a page not reached, like every other, is left empty with an empty quality."""
    extracted = Extracted([""] * count, quality=[{} for _ in range(count)])
    bounds = {"locale": formats.LOCALE, "ocr_seconds": OCR_DOCUMENT_SECONDS, "max_pixels": RENDER_MAX_PIXELS,
              "executor": _OCR, "parallel": OCR_PARALLEL}
    if _pdf_original(original) is not None:
        found = doc_pages.ocr_pdf(original, numbers, _worker, dpi=OCR_DPI, **bounds)
    else:
        data = original.read_bytes() if isinstance(original, Path) else original
        found = doc_pages.ocr_image(data, numbers, _worker, **bounds)
    for page in found.pages:
        if page.status != "unread":
            extracted.pages[page.number - 1], extracted.quality[page.number - 1] = page.text, _quality(page)
    return extracted


def _retryable_ocr(card: dict[str, Any]) -> bool:
    return any(p.get("status") == "failed" for p in card.get("coverage", {}).get("pages", []))


def _drop_pages(db: sqlite3.Connection, doc_id: int) -> None:
    for chunk_id, text in db.execute("SELECT id, text FROM chunks WHERE doc_id = ?", (doc_id,)).fetchall():
        db.execute("INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES('delete', ?, ?)", (chunk_id, text))
    db.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
    db.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))


def _pdf_original(original: Path | bytes | None) -> Path | bytes | None:
    """`original` when it is a PDF, else None (a .p7m envelope, a DOCX, a photo)."""
    if isinstance(original, Path):
        with original.open("rb") as f:
            head = f.read(1024)
    else:
        head = (original or b"")[:1024]
    return original if head.lstrip().startswith(b"%PDF-") else None


def _ocr_original(original: Path | bytes | None) -> Path | bytes | None:
    """`original` when the OCR can read it again page by page: a PDF, or a TIFF of several pages; else None."""
    if original is None or _pdf_original(original) is not None:
        return original
    data = original.read_bytes() if isinstance(original, Path) else original
    return original if doc_pages.image_pages(data) > 1 else None


def _link_upload(db: sqlite3.Connection, doc_id: int, sha: str) -> None:
    """The upload of `sha` belongs to the document; its bytes are the case file's `files/<sha>`."""
    db.execute("INSERT OR IGNORE INTO uploads SELECT ?,id,name,mime,NULL,added FROM docs WHERE id=?", (sha, doc_id))
    db.execute("UPDATE uploads SET doc_id = ? WHERE sha = ?", (doc_id, sha))


def _file_sha(path: Path) -> str:
    """The SHA-256 of a file, read a megabyte at a time."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(_MB):
            digest.update(block)
    return digest.hexdigest()


def _free_name(db: sqlite3.Connection, name: str) -> str:
    """The same name again with other bytes: a new version, kept beside the old one ("decreto (2).pdf")."""
    taken = {r[0] for r in db.execute("SELECT name FROM docs WHERE NOT removed UNION SELECT name FROM aliases")}
    shown, n = name, 2
    while shown in taken:
        stem, dot, ext = name.rpartition(".")
        shown = f"{stem} ({n}).{ext}" if dot else f"{name} ({n})"
        n += 1
    return shown


def _index_page(db: sqlite3.Connection, doc_id: int, number: int, text: str) -> None:
    """A page and its passages, in the tables and in the full-text index."""
    db.execute("INSERT INTO pages VALUES(?,?,?)", (doc_id, number, text))
    for chunk in _chunks(text):
        chunk_id = db.execute("INSERT INTO chunks(doc_id, page, text) VALUES(?,?,?)", (doc_id, number, chunk)).lastrowid
        db.execute("INSERT INTO chunks_fts(rowid, text) VALUES(?,?)", (chunk_id, chunk))


def _alias(db: sqlite3.Connection, name: str, doc_id: int, added: float) -> None:
    """`name` is another copy of the document. Attached before the copy kept (read in parallel, it finished
    later), it gives the document its place: the decree picked first stays doc. 1 whichever copy was read first."""
    if db.execute("SELECT 1 FROM docs WHERE id = ? AND name = ?", (doc_id, name)).fetchone() is None:
        db.execute("INSERT OR IGNORE INTO aliases VALUES(?, ?)", (name, doc_id))
    db.execute("UPDATE docs SET added = min(added, ?) WHERE id = ?", (added, doc_id))


_RANGE = r"\d+(?:\s*[-–]\s*\d+)?"
_PAGE_SHORT = rf"p(?:ag)?\.?\s*{_RANGE}"
_PAGE_ANY = rf"p(?:ag)?(?:g|ine|ina)?\.?\s*{_RANGE}"


def as_productions(text: str, names: dict[int, str], internal: frozenset[int] = frozenset(),
                   aliases: dict[str, int] | None = None, precedents: dict[int, str] | None = None) -> str:
    """In an atto a document is a production: "[perizia.pdf, p. 3]" becomes "(doc. 4)", the number on its card,
    and a bare file name becomes "doc. 4". The page reference stays in the chat answers, not in what is filed.
    The firm's own notes (`internal`, by number) are never produced: their citations are dropped.
    A precedent of another trial (`precedents`, by number) is case law, not a production: it is cited by its
    reference and keeps the page, "(Cass. SU n. 38343/2014, p. 65)". `names`: {number on the card: file name}."""
    known = [*names.items(), *((index, name) for name, index in (aliases or {}).items())]
    for index, label in (precedents or {}).items():
        text = re.sub(rf"\(\s*doc\.\s*{index}\s*(?:,\s*({_PAGE_SHORT}))?\s*\)",
                      lambda m, label=label: f"({label}, {m[1]})" if m[1] else f"({label})", text, flags=re.IGNORECASE)
        text = re.sub(rf"\bdoc\.\s*{index}(?!\d)", label, text, flags=re.IGNORECASE)
    for index, name in sorted(known, key=lambda item: -len(item[1])):
        if name.lower() not in text.lower():
            continue
        quoted = re.escape(name)
        if index in (precedents or {}):
            label = precedents[index]
            text = re.sub(rf"[\[(]\s*{quoted}\s*,\s*({_PAGE_ANY})\s*[\])]",
                          lambda m, label=label: f"({label}, {m[1]})", text, flags=re.IGNORECASE)
            text = re.sub(rf"[\[(]\s*{quoted}\s*[\])]", f"({label})", text, flags=re.IGNORECASE)
            text = re.sub(quoted, label, text, flags=re.IGNORECASE)
            continue
        shown = "" if index in internal else f" (doc. {index})"
        text = re.sub(rf"\s*[\[(]\s*{quoted}(?:\s*,\s*{_PAGE_ANY})?\s*[\])]",
                      shown, text, flags=re.IGNORECASE)
        if index in internal:
            for pattern in (rf"[;,]?\s*(?:vedi|cfr\.?)\s*{quoted}", rf"\s*[;,]\s*{quoted}(?=\s*[;,.\n]|$)",
                            rf"{quoted}\s*[;,]\s*", quoted):
                text = re.sub(pattern, "", text, flags=re.IGNORECASE)
        else:
            text = re.sub(quoted, f"doc. {index}", text, flags=re.IGNORECASE)
    for index in internal:
        text = re.sub(rf",?\s*(?:come\s+(?:indicato|risulta|riportato|emerge)\s+(?:dal|nel|nell['’]|dall['’])\s*"
                      rf"(?:documento|allegato)\s*)?\(doc\.\s*{index}\)", "", text, flags=re.IGNORECASE)
    return re.sub(r"(\(doc\. \d+\))(?:\s*\1)+", r"\1", text)


def _pages(spec: str, count: int) -> list[int]:
    """"3", "2-4", "1, 3, 5-6", "tutte" or nothing (from the first) -> page numbers within the document."""
    spec = (spec or "").strip().lower()
    if not spec or spec.startswith("tutt"):
        return list(range(1, count + 1))
    wanted: list[int] = []
    for a, b in re.findall(r"(\d+)\s*(?:[-–]\s*(\d+))?", spec):
        start, end = int(a), int(b or a)
        wanted += range(max(1, start), min(count, max(start, end)) + 1)
    return list(dict.fromkeys(wanted)) or list(range(1, count + 1))
