"""The case file of a conversation: every attachment the lawyer gave, read once and kept for the whole thread.

A lawyer's request is about the papers ("opponi questo decreto", "cosa dice la perizia sui vizi?"), and a
case often arrives as many files at once. So every attachment - sent with a run, or uploaded on its own as
soon as it is picked - is read into pages (the PDF text layer, OCR for scanned pages and photos, signed
.p7m envelopes, DOCX, plain text), split into passages and indexed in the thread's own SQLite file.
Every later turn of the same conversation then gets, without spending a model call:
- a card per document: kind, court and R.G., dates, amounts, pages - what the lawyer writes on the folder;
- the passages that match the request, each with [file, p. N];
- two server tools to read further: cerca_negli_allegati and leggi_allegato.
The text stays on this server, never in the logs, and is deleted after `ttl_days` without use.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import uuid
import zipfile
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from . import ocr, outline
from .amounts import amounts_in, show_amount
from .dates import dates_in, show_date
from .lexicon import ITALIAN_STOPWORDS, REQUEST_WORDS, VERB_NOUNS, fts_query
from .limits import MAX_DOCS, MAX_FILE_BYTES
from .matrix import ranked
from .precedents import card_note
from .provenance import render_passage
from .references import CASE_FILE_REMINDER
from .text_quality import issue as text_issue

_MB = 1024 * 1024
MAX_DOCX_XML_BYTES = 60 * _MB  # of word/document.xml, uncompressed: a bigger one is not read
# The gap between two places `Store.reserve` gives: far above the clock's resolution, far below any two real uploads.
STAMP_STEP_S = 0.001
MAX_PAGES = 5000            # per document
OCR_MAX_PAGES = MAX_PAGES  # bounded by the document page limit, not a separate silent OCR prefix
OCR_DOCUMENT_SECONDS = 900
OCR_PARALLEL = ocr.WORKERS  # isolated worker and local development share the same bound
OCR_DPI = 300
# A page is rendered (for OCR, for the export review) up to this many pixels, then at the resolution that fits: a
# drawing in A0 still reads, and a page declared 14400 pt wide no longer takes gigabytes of the API's memory (and the
# whole service with it).
RENDER_MAX_PIXELS = 40_000_000
P7M_TIMEOUT_S = 60
CHUNK_CHARS = 1100
SECTION_CHARS = 3000       # a "page" of a DOCX or text file without page breaks
CONTEXT_BUDGET = 7000      # cards + passages in the user message
FULL_TEXT_CHARS = 6000     # a case file this small goes in whole
READ_BUDGET = 7000         # leggi_allegato, per call
SEARCH_BUDGET = 5000       # cerca_negli_allegati, per call
HEAD_CHARS = 3000          # of a document, where its kind and court are looked for
ROLL_CHARS = 20000         # of a document, where its R.G. is looked for
INCIPIT_CHARS = 220        # of a document, kept on its card
INCIPIT_SHOWN = 160        # of the incipit, in the card line
CARD_AMOUNTS = 6           # the largest amounts a card keeps
LINE_AMOUNTS = 4           # of those, in the card line
LINE_DATES = 6             # dates in a card line before the middle ones are elided
PASSAGE_OVERHEAD = 40      # characters a passage costs beyond its text: its [file, p. N] and the blank lines
MAP_CHARS = 1800           # of the context budget a precedent's map of voices may take, at most
ANCHOR_CHARS = 60          # of a passage, searched on its page to find where it starts
NAMED_HITS = 12            # passages from the files the request names
ANY_HITS = 24              # passages from the whole case file
COURT_CANDIDATES = 160     # passages of a precedent looked at before keeping the best of the Court's own pages
COURT_HITS = 10
TOOL_HITS = 12             # cerca_negli_allegati
INTERNAL = "note interne"   # the kind of a document that is read but never produced
INJUNCTION = "decreto ingiuntivo"
NOTICE = "relata di notifica"
# The notification relate and the injunction decree carry the date a deadline runs from.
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

# pdfium is not thread-safe: every call into it is serialised; the OCR, the slow part, runs outside.
_PDFIUM = threading.Lock()
_OCR = ThreadPoolExecutor(OCR_PARALLEL, thread_name_prefix="ocr")


class AttachmentError(Exception):
    """A file that cannot be added: too big, empty, too many files."""


# -- reading ------------------------------------------------------------------------------------------------

@dataclass
class Extracted:
    pages: list[str]
    scanned: int = 0           # pages without a text layer
    ocr: int = 0               # of those, read with OCR
    notes: list[str] = field(default_factory=list)  # what could not be read
    sections: bool = False     # "pages" are sections of a file that has none (DOCX, text)
    quality: list[dict[str, Any]] = field(default_factory=list)
    total_pages: int = 0
    content_complete: bool = True

    def coverage(self) -> dict[str, Any]:
        pages = self.quality or [{"page": n, "method": "text", "status": "read" if text else "empty",
                                 "chars": len(text), "confidence": None}
                                for n, text in enumerate(self.pages, 1)]
        total = self.total_pages or len(self.pages)
        return {"total": total, "indexed": len(self.pages), "omitted": max(0, total-len(self.pages)),
                "unit": "section" if self.sections else "page", "pages": pages,
                "unextracted_content": not self.content_complete,
                "complete": self.content_complete and bool(total) and total == len(pages) and all(p["status"] == "read" for p in pages)}


def _clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("￾", "")
    text = re.sub(r"([a-zà-ÿ])-\n([a-zà-ÿ])", r"\1\2", text)  # "inadem-\npimento"
    text = re.sub(r"[ \t\u00a0\u2009\u200b]+", " ", text)  # incl. no-break, thin and zero-width spaces
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def ocr_available() -> bool:
    return bool(os.environ.get("OCR_WORKER_SOCKET")) or shutil.which("tesseract") is not None


def render_scale(width: float, height: float, scale: float) -> float:
    """`scale` for a page `width` x `height` points, lowered to stay within RENDER_MAX_PIXELS."""
    pixels = width * height * scale * scale
    return scale if pixels <= RENDER_MAX_PIXELS else scale * (RENDER_MAX_PIXELS / pixels) ** 0.5


def ocr_scale(width: float, height: float) -> float:
    """The render scale of a page `width` x `height` points for OCR: OCR_DPI, within RENDER_MAX_PIXELS."""
    return render_scale(width, height, OCR_DPI / 72)


def _read_scans(pdf: Any, scans: list[int], out: Extracted) -> int:
    """OCRs the scanned pages into `out.pages`; returns how many tesseract could not read."""
    # Rendered one at a time (pdfium), read in parallel (tesseract); a bounded window keeps memory flat.
    pending: list[tuple[int, Future[ocr.OcrResult]]] = []
    failed = 0
    deadline = time.monotonic() + OCR_DOCUMENT_SECONDS

    def collect(item: tuple[int, Future[ocr.OcrResult]]) -> None:
        nonlocal failed
        index, future = item
        result = future.result()
        out.quality[index] = result.quality(index+1)
        if result.status == "failed":
            failed += 1
            return
        text = _clean(result.text)
        if text:
            out.pages[index] = text
            out.ocr += 1

    for i in scans:
        if time.monotonic() > deadline:
            out.notes.append("Tempo OCR esaurito: pagine residue non lette; usare riesamina_allegato per pagine mirate")
            break
        with _PDFIUM:
            page = pdf[i]
            image = page.render(scale=ocr_scale(*page.get_size()), grayscale=True).to_pil()
            page.close()
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        pending.append((i, _OCR.submit(ocr.read_page, buffer.getvalue())))
        if len(pending) >= OCR_PARALLEL * 2:
            collect(pending.pop(0))
    for item in pending:
        collect(item)
    return failed


def _pdf(data: bytes) -> Extracted:
    import pypdfium2 as pdfium

    try:
        with _PDFIUM:
            pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        protected = "password" in str(e).lower()
        return Extracted([], notes=["PDF protetto da password" if protected else "PDF danneggiato o non leggibile"])
    out = Extracted([])
    try:
        with _PDFIUM:
            count = len(pdf)
        out.total_pages = count
        if count > MAX_PAGES:
            out.notes.append(f"lette le prime {MAX_PAGES} pagine su {count}")
        scans: list[int] = []
        for i in range(min(count, MAX_PAGES)):
            with _PDFIUM:
                page = pdf[i]
                textpage = page.get_textpage()
                text = textpage.get_text_range()
                textpage.close()
                page.close()
            out.pages.append(_clean(text))
            out.quality.append({"page": i+1, "method": "native", "status": "read", "chars": len(_clean(text)),
                                "confidence": None})
            if reason := text_issue(text):
                scans.append(i)
                out.quality[-1].update(method="ocr", status="unread", reason=reason)
        out.scanned = len(scans)
        if scans and not ocr_available():
            out.notes.append(f"{len(scans)} pagine scansionate non lette (OCR non installato)")
            return out
        if len(scans) > OCR_MAX_PAGES:
            out.notes.append(f"{len(scans) - OCR_MAX_PAGES} pagine scansionate oltre le prime {OCR_MAX_PAGES} non lette")
        failed = _read_scans(pdf, scans[:OCR_MAX_PAGES], out)
    finally:
        with _PDFIUM:
            pdf.close()
    if failed:
        # Always told, even when no page was read: the agent must not argue on a half-read document as if whole.
        out.notes.append(f"{failed} pagine scansionate non lette (OCR non riuscito)")
    blank = sum(p.get("status") == "empty" for p in out.quality)
    if blank > 0 and out.ocr:
        out.notes.append(f"{blank} pagine senza testo leggibile")
    return out


def _image(data: bytes) -> Extracted:
    if not ocr_available():
        return Extracted([""], scanned=1, notes=["immagine non letta (OCR non installato)"])
    result = _OCR.submit(ocr.read_page, data).result()
    text = _clean(result.text)
    return Extracted([text], scanned=1, ocr=1 if text else 0,
                     notes=[] if text else ["immagine senza testo leggibile; verificare l'originale"],
                     quality=[result.quality(1)])


def _docx(data: bytes) -> Extracted:
    from .ooxml import read
    try:
        text, notes = read(data, MAX_DOCX_XML_BYTES)
    except (zipfile.BadZipFile, KeyError, ValueError, ElementTree.ParseError):
        return Extracted([], notes=["DOCX danneggiato o troppo grande"])
    result = _sections(text)
    result.content_complete = not any('non estratto' in n or 'non trascritti' in n for n in notes)
    result.notes.extend(notes)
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


def _plain_text(data: bytes) -> Extracted:
    for encoding in ("utf-8", "cp1252"):
        try:
            return _sections(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return _sections(data.decode("latin-1"))


def _p7m(data: bytes) -> bytes | None:
    """The signed file inside a CAdES envelope (atti notificati via PEC, PCT): openssl unwraps DER or PEM."""
    for form in ("DER", "PEM"):
        try:
            done = subprocess.run(["openssl", "cms", "-verify", "-noverify", "-inform", form, "-binary"], input=data,
                                  capture_output=True, timeout=P7M_TIMEOUT_S, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if done.returncode == 0 and done.stdout:
            return done.stdout
    return None


def extract(name: str, mime: str, data: bytes, depth: int = 0) -> Extracted:
    lower = name.lower()
    if lower.endswith(".p7m") and depth < 3:
        inner = _p7m(data)
        if inner is None:
            return Extracted([], notes=["busta firmata .p7m non apribile"])
        return extract(name[:-4], "", inner, depth + 1)
    if data[:5] == b"%PDF-" or lower.endswith(".pdf") or mime == "application/pdf":
        return _pdf(data)
    if mime.startswith("image/") or re.search(r"\.(?:png|jpe?g|tiff?|bmp|webp)$", lower):
        return _image(data)
    if lower.endswith(".docx") or data[:2] == b"PK":
        return _docx(data)
    if mime.startswith("text/") or re.search(r"\.(?:txt|md|csv|eml|xml|html?)$", lower):
        return _plain_text(data)
    return Extracted([], notes=["formato non supportato (usa PDF, DOCX, immagini o testo)"])


# -- the card -----------------------------------------------------------------------------------------------

# What the document is, from its opening: the earliest match wins ("RICORSO PER DECRETO INGIUNTIVO" is a
# ricorso, "TRIBUNALE DI ... DECRETO INGIUNTIVO" a decreto).
_KINDS = [(kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in (
    # The client's or the firm's own notes: read them, never produce them ("note di trattazione" is a memoria).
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
# "Tribunale di Reggio Emilia", never "Tribunale di Milano Sezione" (nor the line below).
_COURT = re.compile(r"\b(Tribunale(?:[ \t]+ordinario)?|Corte[ \t]+d['’][ \t]?appello|Giudice[ \t]+di[ \t]+pace|"
                    r"Corte[ \t]+di[ \t]+cassazione|T\.?[ \t]?A\.?[ \t]?R\.?)[ \t]+(?:di[ \t]+|del[ \t]+|per[ \t]+(?:il|la)[ \t]+)?"
                    r"([A-Za-zÀ-ÿ'’]{3,}(?:[ \t]+(?!(?:sezion|sez\b|ufficio|giudice|il\b|la\b|in\b|nel|del|r\.?\s?g|n\.)\w*)"
                    r"[A-Za-zÀ-ÿ]{4,})?)", re.IGNORECASE)
# The roll number written after "R.G." comes first: "N. 4521/2024" before "R.G." on the next line is the decree's own.
_ROLL_AFTER = re.compile(r"\bR\.?\s?G\.?(?:\s?N\.?\s?R\.?)?[ \t]*(?:n\.?[ \t]*)?(\d{1,6}[ \t]*/[ \t]*\d{2,4})", re.IGNORECASE)
_ROLL_BEFORE = re.compile(r"\bn\.[ \t]*(\d{1,6}[ \t]*/[ \t]*\d{4})[ \t]*R\.?\s?G\b", re.IGNORECASE)


def _title(text: str) -> str:
    """"TRIBUNALE" -> "Tribunale", "T.A.R." stays; words written normally are left alone."""
    return " ".join(w.capitalize() if w.isupper() and "." not in w else w for w in text.split())


# Pages read with OCR. The lawyer is told to check them (the app shows the card's notes as they are), the model to
# report them as read: "da verificare" on every card line made it hedge figures it had read right (rfc/002).
_OCR_NOTE = "{} pagine lette con OCR (cifre e nomi da verificare)"
_OCR_NOTE_FOUND = re.compile(re.escape(_OCR_NOTE).replace(r"\{\}", r"(\d+)"))
_OCR_FOR_THE_MODEL = (r"\1 pagine lette con OCR: riporta cifre e nomi come sono; segnala solo un contrasto tra "
                      r"due punti del fascicolo")


def ocr_documents(cards: list[dict[str, Any]]) -> frozenset[int]:
    """Document numbers whose extracted text includes OCR; no page-level OCR flag is persisted."""
    return frozenset(int(card["index"]) for card in cards
                     if any(_OCR_NOTE_FOUND.fullmatch(note) for note in card.get("notes") or []))


def _card(name: str, mime: str, extracted: Extracted) -> dict[str, Any]:
    text = "\n".join(extracted.pages)
    head = text[:HEAD_CHARS]
    found = [(m.start(), kind) for kind, pattern in _KINDS if (m := pattern.search(head))]
    court = _COURT.search(head)
    roll = _ROLL_AFTER.search(text[:ROLL_CHARS]) or _ROLL_BEFORE.search(text[:ROLL_CHARS])
    dates = sorted(dates_in(text))
    amounts = sorted(amounts_in(text), reverse=True)
    notes = list(extracted.notes)
    if extracted.ocr:
        notes.insert(0, _OCR_NOTE.format(extracted.ocr))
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
        # Cards saved before keep the lawyer's wording: the model's is made when the line is.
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


# -- passages -----------------------------------------------------------------------------------------------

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


# Words of a request that name the work or the files, not what is in them.
_NOISE = re.compile(r"\b(?:allegat\w*|document\w*|file|pdf|docx|fascicol\w*|carte|leggi|legg\w+|analizz\w*|riassum\w*|"
                    r"esamin\w*|redig\w*|scriv\w*|prepar\w*|bozza|controlla\w*|verifica\w*|guarda\w*|base|questo|"
                    r"questa|questi|queste|sopra|sotto)\b", re.IGNORECASE)
# A request that asks to read the files as a whole: their opening matters more than any match.
_READ_ALL = re.compile(r"\b(?:analizz|riassum|sintes|esamin|leggi|valut|cosa\s+(?:ne\s+pensi|dice|dicono|contien)|"
                       r"di\s+cosa\s+tratta|allegat)", re.IGNORECASE)
_FIGURE = re.compile(r"\d[\d./,]*\d|\d")
_WORD = re.compile(r"[a-zà-ÿ]{4,}")
# "art. 437", "artt. 40 e 41", "comma 2": a norm the request names, on every page of a judgment that applies it -
# looked up verbatim it filled the passages with the first pages that cite it (pp. 48 and 52 of Cass. SU
# 38343/2014, not the reasons on pp. 64-65). Amounts, dates and roll numbers stay figures.
_NORM_NUMBER = re.compile(r"(?i)\b(?:artt?\.?|articol[oi]|comm[ai]|co\.|lett\.)\s*(?:\d+\w*\s*(?:,|e)\s*)*$")


def _words(text: str) -> set[str]:
    """The words of at least four letters, lower case: what a name or a request is matched on."""
    return set(_WORD.findall(text.lower()))


def _kind_of(row: sqlite3.Row) -> str:
    return _card_data(row)["kind"]


def _card_data(row: sqlite3.Row) -> dict[str, Any]:
    return json.loads(row["card"])


def _figures(query: str) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in _FIGURE.finditer(query)
                              if len(re.sub(r"\D", "", m.group(0))) >= 3 and not _NORM_NUMBER.search(query[:m.start()])))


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


# -- the store ----------------------------------------------------------------------------------------------

class Store:
    """Every conversation's case file: <root>/<sha256(session)[:32]>/fascicolo.sqlite."""

    def __init__(self, root: str, ttl_days: int = 30) -> None:
        self.root = Path(root)
        self.ttl_s = ttl_days * 86400
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._stamped: dict[str, float] = {}  # each session's last stamp given by `reserve`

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
        db.executescript(_SCHEMA)  # also brings a case file from an older version up to date
        if "removed" not in {r[1] for r in db.execute("PRAGMA table_info(docs)")}:
            db.execute("ALTER TABLE docs ADD COLUMN removed INTEGER NOT NULL DEFAULT 0")
        os.utime(path.parent)  # last use, for the TTL purge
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
        the lawyer gave them, not the order a parallel read finished in, and counting the removed ones."""
        return db.execute("SELECT id, sha, name, pages, chars, card, number FROM (SELECT *, ROW_NUMBER() OVER "
                          "(ORDER BY added, id) AS number FROM docs) WHERE NOT removed ORDER BY number").fetchall()

    # -- writing (blocking: call it in a thread) -----------------------------------------------------------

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

    def add(self, session: str, name: str, mime: str, data: bytes, added: float | None = None) -> dict[str, Any]:
        """Reads one file into the case file; the same bytes twice are read once. Returns its card.
        `added` places it in the case file (files read together keep the order they were attached in, taken with
        `reserve`); without it the file goes last."""
        added = self.reserve(session)[0] if added is None else added
        if not data:
            raise AttachmentError(f"{name}: file vuoto")
        if len(data) > MAX_FILE_BYTES:
            raise AttachmentError(f"{name}: oltre {MAX_FILE_BYTES // _MB} MB")
        sha = hashlib.sha256(data).hexdigest()
        lease = uuid.uuid4().hex
        with self._lock(session), self._case(session, create=True) as db:
            assert db is not None
            if row := _doc_with_sha(db, sha):
                with db:
                    _alias(db, name, row["id"], added)
                    _keep_original(db, row["id"], data)
                previous = self._card_of(db, row["id"])
                if not _retryable_ocr(previous):
                    return previous
            if row is None and db.execute("SELECT count(*) FROM docs WHERE NOT removed").fetchone()[0] >= MAX_DOCS:
                raise AttachmentError(f"{name}: il fascicolo ha già {MAX_DOCS} documenti")
            with db:
                db.execute("INSERT OR IGNORE INTO uploads VALUES(?,NULL,?,?,?,?)", (sha, name, mime, data, added))
                db.execute("INSERT INTO ingestions VALUES(?,?,?)", (lease, sha, name))
        # Read outside the lock: several files of one conversation are read at the same time.
        try:
            extracted = extract(name, mime, data)
        except Exception:
            with self._lock(session), self._case(session) as db:
                if db is not None:
                    with db:
                        db.execute("DELETE FROM ingestions WHERE token=?", (lease,))
            raise
        card = _card(name, mime, extracted)
        card["coverage"] = extracted.coverage()
        # Different uploaded bytes remain distinct evidence even when their extracted text agrees.
        text_sha = None  # Retained database column for old versions; byte identity alone owns a document.
        with self._lock(session), self._case(session) as db:
            if db is None:
                raise AttachmentError(f"{name}: estrazione annullata dalla cancellazione del fascicolo")
            with db:
                if not db.execute("DELETE FROM ingestions WHERE token=?", (lease,)).rowcount:
                    raise AttachmentError(f"{name}: estrazione annullata dalla cancellazione dell'allegato")
                if row := _doc_with_sha(db, sha):
                    _alias(db, name, row["id"], added)
                    _keep_original(db, row["id"], data)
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
                _keep_original(db, doc_id, data)
                for number, text in enumerate(extracted.pages, 1):
                    _index_page(db, doc_id, number, text)
            return {**self._card_of(db, doc_id), "new": True}  # read now, not found already there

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
                    with db:
                        cancelled = db.execute("DELETE FROM ingestions WHERE name=?", (ref,)).rowcount
                        pending = db.execute("DELETE FROM uploads WHERE name = ? AND doc_id IS NULL", (ref,)).rowcount
                        aliases = db.execute("DELETE FROM aliases WHERE name = ?", (ref,)).rowcount
                        if aliases:
                            db.execute("DELETE FROM uploads WHERE name = ?", (ref,))
                        return aliases or pending or int(bool(cancelled))
                with db:
                    for d in gone:
                        db.execute("DELETE FROM ingestions WHERE sha=? OR name=?", (d["sha"], ref))
                        _drop_pages(db, d["id"])
                        db.execute("DELETE FROM originals WHERE doc_id = ?", (d["id"],))
                        db.execute("DELETE FROM uploads WHERE doc_id = ?", (d["id"],))
                        db.execute("DELETE FROM aliases WHERE doc_id = ?", (d["id"],))
                        # Its number stays taken; the same file attached again is a new document.
                        db.execute("UPDATE docs SET removed = 1, sha = NULL, text_sha = NULL, pages = 0, chars = 0 "
                                   "WHERE id = ?", (d["id"],))
                    db.execute("DELETE FROM notes")  # derived from the documents: rebuilt without it
                return len(gone)

    def purge(self) -> int:
        """Case files unused for longer than the TTL are deleted."""
        if not self.root.exists():
            return 0
        cutoff = time.time() - self.ttl_s
        removed = 0
        for folder in self.root.iterdir():
            try:
                with self._folder_lock(folder.name):
                    if folder.is_dir() and folder.stat().st_mtime < cutoff:
                        shutil.rmtree(folder)
                        removed += 1
            except OSError:
                continue
        return removed

    # -- reading ------------------------------------------------------------------------------------------

    def citation(self, session: str, source_sha: str, page: int, *, quote: str = '',
                 start: int | None = None, end: int | None = None) -> dict:
        from .evidence import EvidencePack
        from .provenance import Evidence, Origin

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

    def source(self, session: str, name: str, page: int = 1, *, original: bool = False) -> dict[str, Any] | bytes | None:
        """An exact, live case-file reference. Never use the model's fuzzy name resolution for navigation.

        Original PDFs keep the same page map as extraction. Older files and other formats expose extracted
        text instead; a text-duplicate alias always points to the canonical document and its own page map.
        """
        with self._lock(session), self._case(session) as db:
            if db is None:
                return None
            if re.fullmatch(r"sha256:[a-f0-9]{64}", name):
                found = db.execute("SELECT * FROM docs WHERE NOT removed AND sha = ?", (name[7:],)).fetchall()
            else:
                found = db.execute("SELECT * FROM docs WHERE NOT removed AND (name = ? OR id IN "
                                   "(SELECT doc_id FROM aliases WHERE name = ?))", (name, name)).fetchall()
            if len(found) != 1 or not 1 <= page <= found[0]["pages"]:
                return None
            row = found[0]
            blob = db.execute("SELECT data FROM originals WHERE doc_id = ?", (row["id"],)).fetchone()
            # A caller-controlled MIME type must never turn an active upload into an inline document.
            pdf = _as_pdf(blob[0]) if blob else None
            if original:
                return pdf
            text = db.execute("SELECT text FROM pages WHERE doc_id = ? AND page = ?", (row["id"], page)).fetchone()
            return {"name": row["name"], "sourceId": row["sha"], "page": page, "pages": row["pages"],
                    "unit": _card_data(row).get("coverage", {}).get("unit", "page"),
                    "text": text[0] if text else "", "hasOriginal": pdf is not None}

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

    def analysis_pages(self, session: str, passages: str, limit: int) -> list[tuple[int, str, int, str]]:
        """Relevant pages first, then document openings; bounded before material enters Python memory."""
        from .provenance import PAGE_REFERENCE
        with self._case(session) as db:
            if db is None:
                return []
            docs = self._docs(db)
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

    def save_note(self, session: str, key: str, data: Any) -> None:
        with self._lock(session), self._case(session) as db:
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
        # Figures first, verbatim: an amount, a date or a roll number is what a lawyer looks up exactly.
        for figure in _figures(query):
            rows += db.execute(f"SELECT c.id, c.doc_id, c.page, c.text, NULL AS bm25, 1 AS exact "
                               f"FROM chunks c WHERE instr(c.text, ?) > 0{where} "
                               "LIMIT ?", (figure, *(doc_ids or []), limit)).fetchall()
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
                precedents: dict[int, str] | None = None) -> tuple[str, str]:
        """The FASCICOLO block of the user message and, apart, the passages it quotes. ("", "") when empty.
        `precedents`: the attached decisions of another trial, by number, with how to cite them."""
        precedents = precedents or {}
        with self._case(session) as db:
            if db is None:
                return "", ""
            docs = self._docs(db)
            if not docs:
                return "", ""
            names = {d["id"]: d["name"] for d in docs}
            cards = [_card_data(d) for d in docs]
            named = [d["id"] for d in _named(docs, prompt)]
            # The precedents' map: who speaks on each page (outline.py).
            numbered = {d["number"]: d["id"] for d in docs}
            voiced = {numbered[i]: self._outline(db, numbered[i]) for i in precedents if i in numbered}
            voiced = {k: v for k, v in voiced.items() if v[0]}
            maps = "\n\n".join(outline.map_note(precedents[i], v[0], sorted(v[1].items()), prompt,
                                                 min(MAP_CHARS, budget // 4))
                                for i in precedents if i in numbered and (v := voiced.get(numbered[i])))
            # Cards: in full while they fit a third of the budget, then one short line each; past that the files
            # attached now and the ones the request names stay, the others go from the oldest.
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
            total = sum(d["chars"] for d in docs)
            chosen: list[tuple[int, int, str]] = []
            if total <= min(FULL_TEXT_CHARS, room):
                chosen = [(r["doc_id"], r["page"], r["text"]) for r in
                          db.execute("SELECT doc_id, page, text FROM pages WHERE text != '' ORDER BY doc_id, page")]
                label = ("TESTO COMPLETO DEGLI ALLEGATI" if all(c.get("coverage", {}).get("complete") for c in cards)
                         else "TESTO ESTRATTO DISPONIBILE; completezza non garantita: consulta copertura_fascicolo")
            else:
                label = "PASSI DEGLI ALLEGATI PERTINENTI ALLA RICHIESTA (il resto con cerca_negli_allegati / leggi_allegato)"
                fresh = [d["id"] for d in docs if d["name"] in new]
                rows = (self._search(db, prompt, named, NAMED_HITS) if named else []) + \
                    self._search(db, prompt, None, ANY_HITS)
                rows = self._court_rows(db, prompt, voiced) + rows
                # "Analizza gli allegati" or a match too thin: the openings of the files at stake fill what the
                # matches leave - after them, so "cosa dice la sentenza sulla penale" still gets page 23 first.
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
            block += (f"\nCopertura di questo contesto: passaggi da {len(supplied)} delle {indexed} unità indicizzate. "
                      "Un passaggio non equivale alla pagina completa. Qualità e omissioni: copertura_fascicolo.")
            if maps:
                block += f"\n\n{maps}"
            if passages:
                block += f"\n\n{label}:\n{passages}"
            return block, passages

    # -- the server tools ---------------------------------------------------------------------------------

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
        import pypdfium2 as pdfium
        with self._lock(session), self._case(session) as db:
            found = _resolve(self._docs(db), ref) if db is not None else []
            if len(found) != 1:
                return {"ok": False, "summary": "Indica un singolo PDF da riesaminare."}
            d = found[0]
            row = db.execute("SELECT data FROM originals WHERE doc_id=?", (d["id"],)).fetchone()
            wanted = _pages(pages, d["pages"]) if pages else []
            if not row or not wanted or len(wanted) > 10:
                return {"ok": False, "summary": "Riesame disponibile per PDF originali, da 1 a 10 pagine indicate per chiamata."}
            raw, doc_id, sha = bytes(row[0]), d["id"], d["sha"]
        with _PDFIUM:
            pdf = pdfium.PdfDocument(raw)
        extracted = Extracted([""] * d["pages"], quality=[{} for _ in range(d["pages"])])
        try:
            _read_scans(pdf, [n-1 for n in wanted], extracted)
        finally:
            with _PDFIUM:
                pdf.close()
        with self._lock(session), self._case(session) as db:
            live = db.execute("SELECT * FROM docs WHERE id=? AND sha=? AND NOT removed", (doc_id, sha)).fetchone()
            if live is None:
                return {"ok": False, "summary": "Documento rimosso durante il riesame."}
            card = _card_data(live)
            quality = {p["page"]: p for p in card.get("coverage", {}).get("pages", [])}
            with db:
                for n in wanted:
                    q = extracted.quality[n-1]
                    if q.get("status") != "read":
                        continue  # never replace usable text with a failed retry
                    for cid, body in db.execute("SELECT id,text FROM chunks WHERE doc_id=? AND page=?", (doc_id, n)):
                        db.execute("INSERT INTO chunks_fts(chunks_fts,rowid,text) VALUES('delete',?,?)", (cid, body))
                    db.execute("DELETE FROM chunks WHERE doc_id=? AND page=?", (doc_id, n))
                    db.execute("DELETE FROM pages WHERE doc_id=? AND page=?", (doc_id, n))
                    _index_page(db, doc_id, n, extracted.pages[n-1])
                    quality[n] = q
                c = card.get("coverage", {})
                c.update(pages=list(quality.values()), complete=len(quality) == c.get("total", -1) and
                         all(q.get("status") == "read" for q in quality.values()))
                card["coverage"] = c
                db.execute("UPDATE docs SET card=?,chars=(SELECT sum(length(text)) FROM pages WHERE doc_id=?) WHERE id=?",
                           (json.dumps(card, ensure_ascii=False), doc_id, doc_id))
                db.execute("DELETE FROM notes")
        success = sum(extracted.quality[n-1].get("status") == "read" for n in wanted)
        return {"ok": success > 0, "summary": f"Riesaminate {success}/{len(wanted)} pagine. "
                "Leggi nuovamente i passaggi con leggi_allegato; controlla copertura_fascicolo."}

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
        from .ooxml import tables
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
            row = db.execute("SELECT data FROM uploads WHERE sha = ?", (found[0]["sha"],)).fetchone()
        try:
            return name, tables(bytes(row[0]), MAX_DOCX_XML_BYTES) if row else []
        except (zipfile.BadZipFile, KeyError, ValueError, ElementTree.ParseError):
            return name, []


def _voice(sections: list[outline.Section], pages: dict[int, str], page: int, text: str) -> str:
    """" · who speaks" for a passage of a document with a map of voices, else nothing."""
    if not sections:
        return ""
    at = max(0, (pages.get(page) or "").find(text[:ANCHOR_CHARS]))
    return f" · {outline.passage_label(sections, page, text, at)}"


def _doc_with_sha(db: sqlite3.Connection, sha: str) -> sqlite3.Row | None:
    return db.execute("SELECT id FROM docs WHERE sha = ?", (sha,)).fetchone()


def _retryable_ocr(card: dict[str, Any]) -> bool:
    return any(p.get("status") == "failed" for p in card.get("coverage", {}).get("pages", []))


def _drop_pages(db: sqlite3.Connection, doc_id: int) -> None:
    for chunk_id, text in db.execute("SELECT id, text FROM chunks WHERE doc_id = ?", (doc_id,)).fetchall():
        db.execute("INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES('delete', ?, ?)", (chunk_id, text))
    db.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
    db.execute("DELETE FROM pages WHERE doc_id = ?", (doc_id,))


def _as_pdf(data: bytes) -> bytes | None:
    return data if data.lstrip().startswith(b"%PDF-") else None


def _keep_original(db: sqlite3.Connection, doc_id: int, data: bytes) -> None:
    """Archive every byte variant; the existing viewer endpoint remains PDF-only."""
    sha = hashlib.sha256(data).hexdigest()
    db.execute("INSERT OR IGNORE INTO uploads SELECT ?,id,name,mime,?,added FROM docs WHERE id=?", (sha, data, doc_id))
    db.execute("UPDATE uploads SET doc_id = ? WHERE sha = ?", (doc_id, sha))
    if _as_pdf(data) is not None:
        db.execute("INSERT OR IGNORE INTO originals VALUES(?, ?)", (doc_id, data))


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


# "p. 3", "pag. 3-4", "pagg. 3-4", "pagine 3" - the page reference of a citation.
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
            # "doc. 3, note_cliente.txt, doc. 5" -> "doc. 3, doc. 5"; "...; vedi note_cliente.txt" -> "..."
            for pattern in (rf"[;,]?\s*(?:vedi|cfr\.?)\s*{quoted}", rf"\s*[;,]\s*{quoted}(?=\s*[;,.\n]|$)",
                            rf"{quoted}\s*[;,]\s*", quoted):
                text = re.sub(pattern, "", text, flags=re.IGNORECASE)
        else:
            text = re.sub(quoted, f"doc. {index}", text, flags=re.IGNORECASE)
    for index in internal:
        # "..., come indicato nel documento (doc. 1)." -> "...."
        text = re.sub(rf",?\s*(?:come\s+(?:indicato|risulta|riportato|emerge)\s+(?:dal|nel|nell['’]|dall['’])\s*"
                      rf"(?:documento|allegato)\s*)?\(doc\.\s*{index}\)", "", text, flags=re.IGNORECASE)
    # Two citations of one document side by side, "(doc. 2) (doc. 2)", read as one.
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
