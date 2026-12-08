"""Every kind of file a person receives: `sniff` says what a file is from its content, with the name only as a hint,
and `read` turns it into text, the sheets or slides it has, and the files inside it. The caller reads those files
again, one level deeper (`MAX_DEPTH`). The readers live beside this module; the limits and what a hostile file costs
are in `guard`, and the caller may pass its own; every word written for a person comes from the caller's `Locale`."""

from __future__ import annotations

import binascii
import csv
import io
import mimetypes
import os
import re
import struct
import zipfile
from collections.abc import Callable
from xml.etree import ElementTree as ET

from . import docx, guard, mail, markup, office, pages, rtf, signed
from .guard import Damaged, Limits, Problem, Read, Refused
from .libreoffice import LibreOffice
from .locales import ENGLISH, Locale
from .pages import Engine

__all__ = ["MAX_DEPTH", "MEDIA_TYPES", "Read", "convert", "mime_of", "read", "sniff"]

MAX_DEPTH = 4  # container levels a caller opens: a mail holds a mail holding a .p7m holding a .zip holding a PDF
_OLE = bytes.fromhex("d0cf11e0a1b11ae1")
_HEIC = frozenset([b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"hevm", b"hevs", b"mif1", b"msf1", b"avif", b"avis"])
_AUDIO_FTYP = frozenset([b"M4A ", b"M4B ", b"M4P "])
_AUDIO_EXT = frozenset([".mp3", ".wav", ".m4a", ".aac", ".ogg", ".oga", ".opus", ".flac", ".wma", ".amr", ".aif", ".aiff", ".mid"])
_VIDEO_EXT = frozenset([".mp4", ".mov", ".avi", ".mkv", ".wmv", ".3gp", ".webm", ".mpg", ".mpeg", ".m4v", ".flv"])
_OLE_EXT = {".doc": "doc", ".xls": "xls", ".ppt": "ppt", ".msg": "msg"}
_MAIL_HEADERS = frozenset(["from", "to", "cc", "date", "subject", "message-id", "mime-version", "received", "return-path",
                           "content-type", "delivered-to", "reply-to", "x-ricevuta", "x-trasporto"])
_MIME = {
    "pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "odt": "application/vnd.oasis.opendocument.text", "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation", "rtf": "application/rtf", "eml": "message/rfc822",
    "msg": "application/vnd.ms-outlook", "zip": "application/zip", "html": "text/html", "xml": "application/xml",
    "csv": "text/csv", "txt": "text/plain", "heic": "image/heic", "doc": "application/msword",
    "xls": "application/vnd.ms-excel", "ppt": "application/vnd.ms-powerpoint", "p7m": "application/pkcs7-mime",
    "tsd": "application/timestamped-data", "m7m": "message/rfc822", "dicom": "application/dicom"}
_EXT = {"pdf": ".pdf", "docx": ".docx", "xlsx": ".xlsx", "pptx": ".pptx", "odt": ".odt", "ods": ".ods", "odp": ".odp",
        "rtf": ".rtf", "eml": ".eml", "msg": ".msg", "zip": ".zip", "html": ".html", "xml": ".xml", "csv": ".csv",
        "txt": ".txt", "heic": ".heic", "doc": ".doc", "xls": ".xls", "ppt": ".ppt", "p7m": ".p7m", "tsd": ".tsd",
        "m7m": ".m7m", "dicom": ".dcm"}
# Every extension this package recognizes, with its media type: each one is read here, by the caller's PDF and
# image readers, or recognized and said unread (recordings, DICOM). A file picker may offer exactly these.
MEDIA_TYPES = {
    **{ext[1:]: _MIME[kind] for kind, ext in _EXT.items()},
    "htm": _MIME["html"], "md": "text/markdown", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "tif": "image/tiff", "tiff": "image/tiff", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp",
    "heif": "image/heif", "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "mp4": "video/mp4",
    "mov": "video/quicktime",
}
_IMAGES = ((b"\x89PNG\r\n\x1a\n", "image/png", ".png"), (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
           (b"II*\x00", "image/tiff", ".tif"), (b"MM\x00*", "image/tiff", ".tif"), (b"II+\x00", "image/tiff", ".tif"),
           (b"GIF87a", "image/gif", ".gif"), (b"GIF89a", "image/gif", ".gif"))
# How a note names a format: by its acronym, the same in every language, else by the locale's phrase.
_ACRONYM = {"xlsx": "XLSX", "pptx": "PPTX", "odt": "ODT", "ods": "ODS", "odp": "ODP", "rtf": "RTF", "msg": "MSG",
            "html": "HTML", "xml": "XML", "csv": "CSV", "doc": "DOC", "xls": "XLS", "ppt": "PPT", "docx": "DOCX"}
_PHRASE = {"eml": "label_eml", "m7m": "label_m7m", "zip": "label_zip", "heic": "label_heic", "p7m": "label_p7m",
           "tsd": "label_tsd"}
_UNITS = {"xlsx": "sheet", "ods": "sheet", "pptx": "slide", "odp": "slide"}
_CONVERTIBLE = frozenset(["doc", "xls", "ppt", "docx", "xlsx", "pptx", "odt", "ods", "odp", "rtf"])
_FOREIGN = frozenset(["msg", "heic"])  # read by C and third-party parsers, which raise whatever a hostile file asks of them
_JUNK = frozenset([".ds_store", "thumbs.db", "desktop.ini"])
_UNREADABLE = (Damaged, zipfile.BadZipFile, ET.ParseError, KeyError, struct.error, UnicodeError, IndexError,
               csv.Error, OSError, EOFError)


def _ext(name: str) -> str:
    return os.path.splitext(name.lower())[1]


def _stem(name: str, loc: Locale) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return os.path.splitext(base)[0] or loc.say("name_document")


def _label(kind: str, loc: Locale) -> str:
    return _ACRONYM.get(kind) or loc.say(_PHRASE.get(kind, "label_file"))


# ---- sniffing ------------------------------------------------------------------------------------------------------

def _peek(data: bytes) -> str:
    """The first characters as text, lower-cased: for the formats that start with words, not with magic bytes."""
    return guard.decode_text(data[:2048]).lstrip("﻿ \t\r\n").lower()


def _is_text(data: bytes) -> bool:
    sample = data[:4096]
    if sample[:3] == b"\xef\xbb\xbf" or sample[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return True
    return b"\0" not in sample and sum(b < 9 or 13 < b < 32 and b != 27 for b in sample) <= len(sample) // 50


def _looks_like_mail(head: str) -> bool:
    names = []
    for line in head.split("\n"):
        line = line.rstrip("\r")
        if not line:
            break
        if line[0] in " \t":
            continue
        found = re.match(r"([a-z][a-z0-9-]{0,40}):", line)
        if found is None:
            return False
        names.append(found[1])
    return len(set(names) & _MAIL_HEADERS) >= 2


def _delimiter(text: str) -> str | None:
    """The delimiter a table of text uses: the one that splits most of the first lines into the same number of cells."""
    lines = [ln for ln in text.split("\n", 40)[:40] if ln.strip()]
    best, score = None, 0
    for candidate in (";", "\t", ","):
        counts = [ln.count(candidate) for ln in lines]
        if counts and counts[0]:
            agree = sum(c == counts[0] for c in counts)
            if agree > score:
                best, score = candidate, agree
    return best


def _der_kind(head: bytes) -> str | None:
    """A CMS ContentInfo is a SEQUENCE whose first element is the OID of its type, so the OID sits right after the
    length, however long that is: nothing else that starts with "0" has it there."""
    if head[:1] != b"\x30" or len(head) < 3:
        return None
    start = 2 + (head[1] & 0x7F if head[1] > 0x80 else 0)
    for oid, kind in ((signed.SIGNED_DATA, "p7m"), (signed.TIMESTAMPED_DATA, "tsd")):
        if head[start:start + 2 + len(oid)] == bytes([6, len(oid)]) + oid:
            return kind
    return None


def _envelope(data: bytes, ext: str) -> str | None:
    """A .p7m or .tsd: as DER, as PEM, or as the bare base64 some portals hand out."""
    if (kind := _der_kind(data[:32])) or data.lstrip()[:20].startswith((b"-----BEGIN PKCS7", b"-----BEGIN CMS")):
        return kind or "p7m"
    if ext in (".p7m", ".tsd", ".m7m") and data[:3] in (b"MII", b"MIA"):
        try:
            return _der_kind(binascii.a2b_base64(re.sub(rb"\s", b"", data[:200])[:64]))
        except binascii.Error:
            return None
    return None


def _ole_kind(data: bytes, ext: str) -> str | None:
    """What an OLE2 file is, by the streams it holds: Word, Excel, PowerPoint, Outlook, or a protected package."""
    try:
        import olefile
        names = {path[0] for path in olefile.OleFileIO(io.BytesIO(data)).listdir(streams=True, storages=True)}
    except ImportError:
        return _OLE_EXT.get(ext)
    except Exception:  # noqa: BLE001 - olefile raises what the damage asks (OSError, struct.error...): the hint stands
        return _OLE_EXT.get(ext)
    if "__properties_version1.0" in names or any(n.startswith("__substg1.0_") for n in names):
        return "msg"
    for stream, kind in (("EncryptedPackage", "encrypted"), ("WordDocument", "doc"), ("Workbook", "xls"), ("Book", "xls"),
                         ("PowerPoint Document", "ppt")):
        if stream in names:
            return kind
    return _OLE_EXT.get(ext)


def _zip_kind(data: bytes, ext: str) -> str:
    """A ZIP, or the Office or OpenDocument file that is one, told by its parts and not by its name."""
    try:
        archive = guard.Archive(data)
    except Refused:
        return "zip"  # the reader says why it will not open it
    except Damaged:
        return {".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx", ".odt": "odt", ".ods": "ods", ".odp": "odp"}.get(ext, "zip")
    if archive.has("mimetype") and archive.size("mimetype") < 256 and not archive.encrypted("mimetype"):
        try:
            declared = archive.read("mimetype", 256).decode("ascii", "replace").strip()
        except Problem:  # an entry that does not read says nothing of what the package is: its parts decide
            declared = ""
        if declared.startswith("application/vnd.oasis.opendocument."):
            kind = declared.rsplit(".", 1)[-1]
            return ("odt" if kind.startswith("text") else "ods" if kind.startswith("spreadsheet")
                    else "odp" if kind.startswith(("presentation", "graphics")) else "zip")
    # The main part decides, with or without `[Content_Types].xml`: some generators leave the index out, and Word
    # opens the file all the same.
    for part, kind in (("word/document.xml", "docx"), ("xl/workbook.xml", "xlsx"), ("ppt/presentation.xml", "pptx")):
        if archive.has(part):
            return kind
    return "opc" if archive.has("[Content_Types].xml") else "zip"


def _media(data: bytes, ext: str) -> str | None:
    if data[:3] == b"ID3" or data[:4] in (b"fLaC", b"OggS", b"MThd") or data[:5] == b"#!AMR" or (
            data[:4] in (b"RIFF", b"FORM") and data[8:12] in (b"WAVE", b"AIFF", b"AIFC")):
        return "audio"
    if data[:4] == b"\x1a\x45\xdf\xa3" or data[:3] == b"FLV" or data[:4] in (b"\x00\x00\x01\xba", b"\x00\x00\x01\xb3") or (
            data[:4] == b"RIFF" and data[8:12] == b"AVI "):
        return "video"
    if data[:8] == bytes.fromhex("3026b2758e66cf11"):  # ASF: .wma is audio, .wmv is video
        return "audio" if ext == ".wma" else "video"
    if data[4:8] == b"ftyp":
        return "audio" if data[8:12] in _AUDIO_FTYP else "video"
    if data[:1] == b"\xff" and data[1] & 0xE0 == 0xE0 and ext in _AUDIO_EXT:
        return "audio"
    return "audio" if ext in _AUDIO_EXT else "video" if ext in _VIDEO_EXT else None


def _binary(data: bytes, ext: str) -> str | None:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if any(data.startswith(magic) for magic, _, _ in _IMAGES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or (
            data[:2] == b"BM" and ext == ".bmp"):
        return "image"
    if data[4:8] == b"ftyp" and data[8:12] in _HEIC:
        return "heic"
    if data.startswith(_OLE):
        return _ole_kind(data, ext)
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        return _zip_kind(data, ext)
    if data[:16].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"{\\rtf"):
        return "rtf"
    if kind := _envelope(data, ext):
        return kind
    if data[128:132] == b"DICM":
        return "dicom"
    if (kind := _media(data, ext)) is not None and not _is_text(data):
        return kind
    return "pdf" if b"%PDF-" in data[:1024] else None


_HTML_MARKERS = re.compile(r"<!doctype html|<html|<head[ >]|<body[ >]|<table[ >]|<p[ >]|<div[ >]|<br")


def _text_kind(data: bytes, ext: str) -> str:
    head = _peek(data)
    if head.startswith("<?xml"):
        return "html" if re.search(r"<!doctype html|<html", head[:1024]) else "xml"
    if head.startswith("<"):  # markup: an HTML page, else an XML document
        if _HTML_MARKERS.search(head[:1024]) or ext in (".htm", ".html", ".xhtml"):
            return "html"
        if ext == ".xml" or re.match(r"<[a-z_][^>]*>", head):
            return "xml"
    elif _looks_like_mail(head):  # a header block at the very start decides, whatever HTML the body holds
        return "m7m" if ext == ".m7m" else "eml"
    elif _HTML_MARKERS.search(head[:1024]):
        return "html"
    if ext in (".csv", ".tsv", ".tab", ".xls", ".xlt") and _delimiter(guard.decode_text(data[:8192])):
        return "csv"
    return "txt"


def sniff(name: str, data: bytes, *, limits: Limits | None = None) -> str | None:
    """What a file is, from its content: the name's extension only tells apart what content cannot (a table of text
    from other text, a recording from noise). A PDF named .docx is "pdf", a ZIP named .pdf is "zip". None when it is
    nothing this package knows, and the caller says so. `limits` are those the caller will `read` it with: an archive
    past them is a "zip", whose reader says why."""
    if not data:
        return None
    ext = _ext(name)
    with guard.within(limits):
        try:
            kind = _binary(data, ext)
        except Exception:  # noqa: BLE001 - a parser of structure meeting damage nobody named: it is nothing we know
            kind = None
    if kind is None and _is_text(data):
        return _text_kind(data, ext)
    return kind


# ---- readers -------------------------------------------------------------------------------------------------------

def mime_of(name: str, data: bytes) -> str:
    """The media type of a file by its content: what the caller passes on as `mime` when it reads a part."""
    kind = sniff(name, data)
    if kind == "image":
        return next((mime for magic, mime, _ in _IMAGES if data.startswith(magic)), "image/webp" if data[8:12] == b"WEBP" else
                    "image/bmp")
    if kind in ("audio", "video"):
        return mimetypes.guess_type(name)[0] or ("audio/mpeg" if kind == "audio" else "video/mp4")
    return _MIME.get(kind or "") or mimetypes.guess_type(name)[0] or "application/octet-stream"


def _part_name(name: str, exts: tuple[str, ...], inner: bytes, hint: str, loc: Locale) -> str:
    """The name of what an envelope holds: "report.pdf.p7m" -> "report.pdf"; a bare "signed.p7m" takes the
    extension its content has."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    for ext in exts:
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    base = guard.clean_name(hint, "") or base or loc.say("name_content")
    if not os.path.splitext(base)[1]:
        kind = sniff(base, inner)
        base += _EXT.get(kind or "") or next((e for magic, _, e in _IMAGES if inner.startswith(magic)), "")
    return base


type _Reader = Callable[[str, bytes, Locale], Read]


def _units(kind: str) -> _Reader:
    def reader(name: str, data: bytes, loc: Locale) -> Read:
        if kind in ("xlsx", "pptx"):
            units, notes, complete, omitted = (office.xlsx if kind == "xlsx" else office.pptx)(data, loc)
        else:
            units, notes, complete, omitted = office.odf(kind, data, loc)
        if kind == "odt":
            return Read(text=units[0], notes=notes, complete=complete, omitted=omitted)
        return Read(text="\n\n".join(units), units=units, unit=_UNITS[kind], notes=notes, complete=complete,
                    omitted=omitted)
    return reader


def _docx(name: str, data: bytes, loc: Locale) -> Read:
    return docx.read(data, locale=loc)


def _rtf(name: str, data: bytes, loc: Locale) -> Read:
    text, notes, complete, omitted = rtf.text(data, loc)
    return Read(text=text, notes=notes, complete=complete, omitted=omitted)


def _web(source: str, loc: Locale, notes: list[str]) -> Read:
    """An HTML page as a Read: what it hides is kept between the hidden marks and noted; its pictures are omitted."""
    found = markup.html_read(source, loc)
    return Read(text=found.text, notes=[*notes, *([loc.say("hidden_text")] if found.hidden else [])],
                omitted=("image",) if found.images else ())


def _html(name: str, data: bytes, loc: Locale) -> Read:
    return _web(guard.decode_text(data), loc, [])


def _xml(name: str, data: bytes, loc: Locale) -> Read:
    if len(data) > guard.limits().max_xml_bytes:
        raise Refused("xml_too_large")
    try:
        root = guard.xml_tree(data)
    except ET.ParseError:
        return _web(guard.decode_text(data), loc, [loc.say("xml_invalid")])
    if guard.local(root.tag) == "FatturaElettronica":
        text, files, notes = markup.fattura(root, loc)
        return Read(text=text, notes=notes, parts=_parts(files))
    text, notes, complete = markup.xml_text(root, loc)
    return Read(text=text, notes=notes, complete=complete)


def _csv(name: str, data: bytes, loc: Locale) -> Read:
    text = guard.decode_text(data)
    budget, lines = guard.Budget(), []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text[:8192]) or ";"):
            line = ";".join(" ".join(cell.split()) for cell in row).rstrip(";")
            if line.strip(";") and not budget.take(line, sum(map(bool, row))):
                break
            if line.strip(";"):
                lines.append(line)
    except csv.Error as e:  # the csv module says why in words only; a field past its limit is the one a hostile file reaches
        too_long = "field limit" in str(e)
        return Read(text=text, notes=[loc.say("csv_cell_too_long") if too_long else loc.say("csv_malformed")])
    notes = [loc.say("csv_cut")] if budget.cut else []
    return Read(text="\n".join(lines), notes=notes, complete=not budget.cut)


def _txt(name: str, data: bytes, loc: Locale) -> Read:
    return Read(text=guard.decode_text(data))


def _parts(files: list[tuple[str, bytes]]) -> list[tuple[str, str, bytes]]:
    return [(n, mime_of(n, raw), raw) for n, raw in files]


def _mail(name: str, data: bytes, loc: Locale) -> Read:
    text, notes, files, complete = mail.eml(data, loc)
    return Read(text=text, notes=notes, parts=_parts(files), complete=complete)


def _msg(name: str, data: bytes, loc: Locale) -> Read:
    text, notes, files, complete = mail.msg(data, loc)
    return Read(text=text, notes=notes, parts=_parts(files), complete=complete)


def _zip(name: str, data: bytes, loc: Locale) -> Read:
    """Each file of the archive as a part. No entry is written anywhere, so no name can climb out of a directory."""
    archive = guard.Archive(data)
    files: list[tuple[str, bytes]] = []
    notes: list[str] = []
    locked: list[str] = []
    for entry in archive.names():
        base = entry.rsplit("/", 1)[-1].lower()
        if entry.startswith("__MACOSX/") or "/__MACOSX/" in entry or base in _JUNK or base.startswith("._") or not archive.size(entry):
            continue
        if archive.encrypted(entry):
            locked.append(entry)
        elif len(files) >= guard.limits().max_parts:
            notes.append(loc.say("zip_over_parts", parts=guard.limits().max_parts))
            break
        else:
            try:
                files.append((guard.clean_name(entry, loc.say("name_file", number=len(files) + 1)), archive.read(entry)))
            except (Refused, Damaged) as e:
                notes.append(f"{entry}: {loc.problem(e)}")
    if locked:
        notes.append(loc.say("zip_locked", count=len(locked), names=", ".join(locked[:5])))
    listing = "\n".join(f"- {n}" for n, _ in files)
    return Read(text=loc.say("zip_listing", count=len(files), listing=listing) if files else "", notes=notes,
                parts=_parts(files), complete=not notes)


def _heic(name: str, data: bytes, loc: Locale) -> Read:
    """A phone's photo of a document becomes a PNG the caller reads with OCR."""
    try:
        import pillow_heif
    except ImportError:
        return Read(notes=[loc.say("heic_missing")], complete=False)
    heif = pillow_heif.open_heif(io.BytesIO(data), convert_hdr_to_8bit=True)
    if heif.size[0] * heif.size[1] > guard.limits().max_image_pixels:
        raise Refused("heic_too_large")
    image = heif.to_pillow()
    image = image if image.mode in ("RGB", "RGBA", "L") else image.convert("RGB")
    png = io.BytesIO()
    image.save(png, "PNG", compress_level=1)
    return Read(notes=[loc.say("heic_converted")], parts=[(_stem(name, loc) + ".png", "image/png", png.getvalue())])


def _p7m(name: str, data: bytes, loc: Locale) -> Read:
    try:
        found = signed.unwrap(data)
    except Damaged:
        found = None
    if found is None and (raw := signed.openssl(data)) is not None:
        found = (raw, "")
    if found is None:
        return Read(notes=[loc.say("p7m_unopenable")], complete=False)
    inner, hint = found
    return Read(notes=[loc.say("p7m_unverified")],
                parts=[(_part_name(name, (".p7m",), inner, hint, loc), mime_of(hint or name, inner), inner)])


def _tsd(name: str, data: bytes, loc: Locale) -> Read:
    found = signed.unwrap(data)
    if found is None:
        return Read(notes=[loc.say("tsd_empty")], complete=False)
    inner, hint = found
    return Read(notes=[loc.say("tsd_unverified")],
                parts=[(_part_name(name, (".tsd",), inner, hint, loc), mime_of(hint or name, inner), inner)])


def _said(key: str) -> _Reader:
    """A reader that reads nothing and says why."""
    def reader(name: str, data: bytes, loc: Locale) -> Read:
        return Read(notes=[loc.say(key)], complete=False)
    return reader


def convert(kind: str, name: str, data: bytes, locale: Locale = ENGLISH, converter: LibreOffice | None = None) -> Read:
    """A file LibreOffice can open, as a PDF part the caller reads: for the old formats (.doc, .xls, .ppt) and as
    the second try for any Office file the readers here could not parse. Without a `converter`, a note says so."""
    try:
        if converter is None:
            raise Problem("converter_missing")
        pdf = converter.convert(data, _EXT.get(kind, ".bin"))
    except Problem as e:
        return Read(notes=[f"{_label(kind, locale)}: {locale.problem(e)}"], complete=False)
    return Read(notes=[locale.say("converted")], parts=[(_stem(name, locale) + ".pdf", "application/pdf", pdf)])


_READERS: dict[str, _Reader] = {
    "xlsx": _units("xlsx"), "pptx": _units("pptx"), "odt": _units("odt"), "ods": _units("ods"), "odp": _units("odp"),
    "docx": _docx, "rtf": _rtf, "html": _html, "xml": _xml, "csv": _csv, "txt": _txt, "eml": _mail, "m7m": _mail,
    "msg": _msg, "zip": _zip, "heic": _heic, "p7m": _p7m, "tsd": _tsd, "audio": _said("not_text"),
    "video": _said("not_text"), "dicom": _said("not_text"), "encrypted": _said("protected"),
    "opc": _said("office_unsupported"),
}


def _paged(found: pages.Pages) -> Read:
    """A PDF's or a photo's pages as a Read, one unit per page: complete when every page of the file was read."""
    complete = bool(found.total) and len(found.pages) == found.total and all(p.status == "read" for p in found.pages)
    units = [p.text for p in found.pages]
    return Read(text="\n\n".join(units), units=units, unit="page", notes=found.notes, complete=complete)


def _capped(out: Read, loc: Locale) -> Read:
    """The text within `max_text_chars`, cut at a line end, and a note when it was cut."""
    cut = False
    if out.units is not None:
        left, kept = guard.limits().max_text_chars, []
        for unit in out.units:
            shown, short = guard.clip(unit, max(left, 0))
            if left > 0:
                kept.append(shown)
            left -= len(unit) + 2
            cut = cut or short or left < 0
        out.units, out.text = kept, "\n\n".join(kept) if cut else out.text
    else:
        out.text, cut = guard.clip(out.text)
    if cut:
        out.notes.append(loc.say("text_cut", chars=loc.count(guard.limits().max_text_chars)))
        out.complete = False
    out.notes = list(dict.fromkeys(out.notes))
    return out


def read(kind: str, name: str, data: bytes, *, locale: Locale = ENGLISH, converter: LibreOffice | None = None,
         ocr: Engine | None = None, limits: Limits | None = None) -> Read:
    """The text, the sheets, slides or pages, the notes and the files inside, of a file `sniff` named, every word in
    `locale`. `converter` is the LibreOffice for the old Office formats and for any Office file the readers could not
    parse: no program is started without one (`LibreOffice()` finds it on the PATH). `ocr` reads photos and the PDF
    pages without a usable text layer (`pages`); without one they are said unread. `limits` bound what the file may
    cost (`guard.LIMITS` without them). A damaged or hostile file never raises: it is a Read with a note and
    `complete` False."""
    with guard.within(limits):
        return _reading(kind, name, data, locale, converter, ocr)


def _reading(kind: str, name: str, data: bytes, locale: Locale, converter: LibreOffice | None,
             ocr: Engine | None) -> Read:
    if kind == "pdf":
        return _capped(_paged(pages.read_pdf(data, engine=ocr, locale=locale)), locale)
    if kind == "image":
        return _capped(_paged(pages.read_image(data, engine=ocr, locale=locale)), locale)
    if kind in _CONVERTIBLE and kind not in _READERS:
        return _capped(convert(kind, name, data, locale, converter), locale)  # the old formats: LibreOffice reads them
    if (reader := _READERS.get(kind)) is None:
        return Read(notes=[locale.say("unknown_format")], complete=False)
    label = _label(kind, locale)
    try:
        out = reader(name, data, locale)
    except Refused as e:
        return Read(notes=[locale.problem(e)], complete=False)
    except _UNREADABLE:
        out = _fallback(kind, name, data, label, locale, converter)
    except Exception:  # noqa: BLE001 - what a hostile file asks of a parser, or a reader's own mistake: a closed reason
        problem = Damaged("damaged", label=label) if kind in _FOREIGN else Refused("unreadable", label=label)
        return Read(notes=[locale.problem(problem)], complete=False)
    return _capped(out, locale)


def _fallback(kind: str, name: str, data: bytes, label: str, loc: Locale, converter: LibreOffice | None) -> Read:
    """A file that did not parse: LibreOffice may still read it; otherwise the note says it is damaged."""
    if kind in _CONVERTIBLE:
        return convert(kind, name, data, loc, converter)
    return Read(notes=[loc.say("damaged", label=label)], complete=False)
