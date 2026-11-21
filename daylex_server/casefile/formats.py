"""Every kind of file a lawyer receives (rfc/051): `sniff` says what a file is from its content, with the name only as a
hint, and `read` turns it into text, the sheets or slides it has, and the files inside it. The caller extracts those
files again, one level deeper (`MAX_DEPTH`). The readers live beside this module; the limits and what a hostile file
costs are in `guard`. Nothing here imports `fascicolo`: the case file calls this, never the other way."""

from __future__ import annotations

import binascii
import csv
import io
import mimetypes
import os
import re
import shutil
import struct
import tempfile
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree as ET

from . import guard, mail, markup, office, rtf, signed
from .guard import Damaged, Read, Refused

__all__ = ["ATTACHABLE", "MAX_DEPTH", "Read", "convert", "mime_of", "read", "sniff", "soffice_convert", "soffice_path"]

MAX_DEPTH = 4  # container levels the caller opens: a PEC mail holds a mail holding a .p7m holding a .zip holding a PDF
_NOT_TEXT = "file conservato, contenuto non leggibile come testo"
_SOFFICE_SLOTS = threading.BoundedSemaphore(guard.SOFFICE_PARALLEL)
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
# The files a lawyer may add to a case file, by extension, with the media type the app sends (rfc/051): each one is
# read here or by the case file (PDF, photos), or kept and said unread (recordings, DICOM). gen_dart writes it into
# the app's file picker, so the app never offers a file the server would not take.
ATTACHABLE = {
    **{ext[1:]: _MIME[kind] for kind, ext in _EXT.items()},
    "htm": _MIME["html"], "md": "text/markdown", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "tif": "image/tiff", "tiff": "image/tiff", "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp",
    "heif": "image/heif", "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "mp4": "video/mp4",
    "mov": "video/quicktime",
}
_IMAGES = ((b"\x89PNG\r\n\x1a\n", "image/png", ".png"), (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
           (b"II*\x00", "image/tiff", ".tif"), (b"MM\x00*", "image/tiff", ".tif"), (b"II+\x00", "image/tiff", ".tif"),
           (b"GIF87a", "image/gif", ".gif"), (b"GIF89a", "image/gif", ".gif"))
_LABEL = {"xlsx": "XLSX", "pptx": "PPTX", "odt": "ODT", "ods": "ODS", "odp": "ODP", "rtf": "RTF", "eml": "E-mail",
          "m7m": "Messaggio .m7m", "msg": "MSG", "zip": "Archivio ZIP", "html": "HTML", "xml": "XML", "csv": "CSV",
          "heic": "Immagine HEIC", "doc": "DOC", "xls": "XLS", "ppt": "PPT", "docx": "DOCX",
          "p7m": "Busta firmata .p7m", "tsd": "Marca temporale .tsd"}
_UNITS = {"xlsx": "sheet", "ods": "sheet", "pptx": "slide", "odp": "slide"}
_CONVERTIBLE = frozenset(["doc", "xls", "ppt", "docx", "xlsx", "pptx", "odt", "ods", "odp", "rtf"])
_FOREIGN = frozenset(["msg", "heic"])  # read by C and third-party parsers, which raise whatever a hostile file asks of them
_ENV_KEPT = frozenset(["PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG", "LC_ALL",
                       "LD_LIBRARY_PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES"])
_JUNK = frozenset([".ds_store", "thumbs.db", "desktop.ini"])
_UNREADABLE = (Damaged, zipfile.BadZipFile, ET.ParseError, KeyError, struct.error, UnicodeError, IndexError,
               csv.Error, OSError, EOFError)


def _ext(name: str) -> str:
    return os.path.splitext(name.lower())[1]


def _stem(name: str) -> str:
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return os.path.splitext(base)[0] or "documento"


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
    except (OSError, ValueError, struct.error, IndexError, KeyError, OverflowError):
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
        declared = archive.read("mimetype", 256).decode("ascii", "replace").strip()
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


def sniff(name: str, data: bytes) -> str | None:
    """What a file is, from its content: the name's extension only tells apart what content cannot (a table of text
    from other text, a recording from noise). A PDF named .docx is "pdf", a ZIP named .pdf is "zip". None when it is
    nothing this module knows, and the caller says so."""
    if not data:
        return None
    kind = _binary(data, ext := _ext(name))
    if kind is None and _is_text(data):
        return _text_kind(data, ext)
    return kind


# ---- readers -------------------------------------------------------------------------------------------------------

def mime_of(name: str, data: bytes) -> str:
    """The media type of a file by its content: what the caller passes on as `mime` when it extracts a part."""
    kind = sniff(name, data)
    if kind == "image":
        return next((mime for magic, mime, _ in _IMAGES if data.startswith(magic)), "image/webp" if data[8:12] == b"WEBP" else
                    "image/bmp")
    if kind in ("audio", "video"):
        return mimetypes.guess_type(name)[0] or ("audio/mpeg" if kind == "audio" else "video/mp4")
    return _MIME.get(kind or "") or mimetypes.guess_type(name)[0] or "application/octet-stream"


def _part_name(name: str, exts: tuple[str, ...], inner: bytes, hint: str = "") -> str:
    """The name of what an envelope holds: "contratto.pdf.p7m" -> "contratto.pdf"; a bare "firma.p7m" takes the
    extension its content has."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    for ext in exts:
        if base.lower().endswith(ext):
            base = base[:-len(ext)]
    base = guard.clean_name(hint, "") or base or "contenuto"
    if not os.path.splitext(base)[1]:
        kind = sniff(base, inner)
        base += _EXT.get(kind or "") or next((e for magic, _, e in _IMAGES if inner.startswith(magic)), "")
    return base


def _units(kind: str) -> Callable[[str, bytes], Read]:
    def reader(name: str, data: bytes) -> Read:
        if kind in ("xlsx", "pptx"):
            units, notes, complete = (office.xlsx if kind == "xlsx" else office.pptx)(data)
        else:
            units, notes, complete = office.odf(kind, data)
        if kind == "odt":
            return Read(text=units[0], notes=notes, complete=complete)
        return Read(text="\n\n".join(units), units=units, unit=_UNITS[kind], notes=notes, complete=complete)
    return reader


def _rtf(name: str, data: bytes) -> Read:
    text, notes, complete = rtf.text(data)
    return Read(text=text, notes=notes, complete=complete)


def _html(name: str, data: bytes) -> Read:
    return Read(text=markup.html_text(guard.decode_text(data)))


def _xml(name: str, data: bytes) -> Read:
    try:
        root = guard.xml_tree(data)
    except ET.ParseError:
        return Read(text=markup.html_text(guard.decode_text(data)), notes=["XML non valido: letto come testo"])
    if guard.local(root.tag) == "FatturaElettronica":
        text, files, notes = markup.fattura(root)
        return Read(text=text, notes=notes, parts=[(n, mime_of(n, raw), raw) for n, raw in files])
    text, notes, complete = markup.xml_text(root)
    return Read(text=text, notes=notes, complete=complete)


def _csv(name: str, data: bytes) -> Read:
    text = guard.decode_text(data)
    budget, lines = guard.Budget(), []
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text[:8192]) or ";"):
            line = ";".join(" ".join(cell.split()) for cell in row).rstrip(";")
            if line.strip(";") and not budget.take(line, sum(map(bool, row))):
                break
            if line.strip(";"):
                lines.append(line)
    except csv.Error:
        return Read(text=text, notes=["CSV con celle troppo lunghe: letto come testo"])
    notes = ["CSV troncato: troppe celle o troppo testo"] if budget.cut else []
    return Read(text="\n".join(lines), notes=notes, complete=not budget.cut)


def _txt(name: str, data: bytes) -> Read:
    return Read(text=guard.decode_text(data))


def _parts(files: list[tuple[str, bytes]]) -> list[tuple[str, str, bytes]]:
    return [(n, mime_of(n, raw), raw) for n, raw in files]


def _mail(name: str, data: bytes) -> Read:
    text, notes, files, complete = mail.eml(data)
    return Read(text=text, notes=notes, parts=_parts(files), complete=complete)


def _msg(name: str, data: bytes) -> Read:
    text, notes, files, complete = mail.msg(data)
    return Read(text=text, notes=notes, parts=_parts(files), complete=complete)


def _zip(name: str, data: bytes) -> Read:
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
        elif len(files) >= guard.MAX_PARTS:
            notes.append(f"Archivio oltre {guard.MAX_PARTS} file: i seguenti non letti")
            break
        else:
            try:
                files.append((guard.clean_name(entry, f"file-{len(files) + 1}"), archive.read(entry)))
            except (Refused, Damaged) as e:
                notes.append(f"{entry}: {e}")
    if locked:
        notes.append(f"{len(locked)} file protetti da password non letti: {', '.join(locked[:5])}")
    listing = "\n".join(f"- {n}" for n, _ in files)
    return Read(text=f"Archivio ZIP con {len(files)} file:\n{listing}" if files else "", notes=notes, parts=_parts(files),
                complete=not notes)


def _heic(name: str, data: bytes) -> Read:
    """A phone's photo of a document becomes a PNG the caller reads with OCR."""
    try:
        import pillow_heif
    except ImportError:
        return Read(notes=["lettore HEIC non installato (pillow-heif)"], complete=False)
    heif = pillow_heif.open_heif(io.BytesIO(data), convert_hdr_to_8bit=True)
    if heif.size[0] * heif.size[1] > guard.MAX_IMAGE_PIXELS:
        raise Refused("immagine HEIC troppo grande")
    image = heif.to_pillow()
    image = image if image.mode in ("RGB", "RGBA", "L") else image.convert("RGB")
    png = io.BytesIO()
    image.save(png, "PNG", compress_level=1)
    return Read(notes=["Foto HEIC convertita in PNG per la lettura con OCR"],
                parts=[(_stem(name) + ".png", "image/png", png.getvalue())])


def _p7m(name: str, data: bytes) -> Read:
    try:
        found = signed.unwrap(data)
    except Damaged:
        found = None
    if found is None and (raw := signed.openssl(data)) is not None:
        found = (raw, "")
    if found is None:
        return Read(notes=["busta firmata .p7m non apribile"], complete=False)
    inner, hint = found
    note = "Documento firmato digitalmente: firma non verificata"
    return Read(notes=[note], parts=[(_part_name(name, (".p7m",), inner, hint), mime_of(hint or name, inner), inner)])


def _tsd(name: str, data: bytes) -> Read:
    found = signed.unwrap(data)
    if found is None:
        return Read(notes=["marca temporale senza documento incluso"], complete=False)
    inner, hint = found
    return Read(notes=["Marca temporale: validità non verificata"],
                parts=[(_part_name(name, (".tsd",), inner, hint), mime_of(hint or name, inner), inner)])


def _unreadable(name: str, data: bytes) -> Read:
    return Read(notes=[_NOT_TEXT], complete=False)


def _protected(name: str, data: bytes) -> Read:
    return Read(notes=["file protetto da password: non leggibile"], complete=False)


def _other_office(name: str, data: bytes) -> Read:
    return Read(notes=["formato Office non supportato: consultare l'originale"], complete=False)


def _by_caller(name: str, data: bytes) -> Read:
    return Read(notes=["tipo letto dal chiamante: PDF e immagini passano dall'estrazione e dall'OCR"], complete=False)


def soffice_path() -> str | None:
    """LibreOffice's launcher: $SOFFICE, the Daylex toolchain on a Windows workstation, then the PATH."""
    if (given := os.environ.get("SOFFICE")) and Path(given).is_file():
        return given
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Daylex" / "toolchains" / "libreoffice" / "program" / "soffice.exe"
    if os.environ.get("LOCALAPPDATA") and local.is_file():
        return str(local)
    return shutil.which("soffice") or shutil.which("libreoffice")


def _profile_template(program: str) -> Path | None:
    """A LibreOffice profile started once and kept: copied into each fresh profile, it saves the first-start work (25 s
    on a Windows workstation). $SOFFICE_PROFILE_TEMPLATE, else the Daylex toolchain's own beside the program."""
    beside = Path(program).parents[2] / "lo-profile-template" if len(Path(program).parents) > 2 else None
    given = os.environ.get("SOFFICE_PROFILE_TEMPLATE")
    return next((p for p in (Path(given) if given else None, beside) if p is not None and (p / "user").is_dir()), None)


def _soffice_env(home: str) -> dict[str, str]:
    """What the converter inherits: the paths and locale it needs to start, and none of the server's secrets."""
    return {**{k: v for k, v in os.environ.items() if k.upper() in _ENV_KEPT}, "HOME": home, "TMPDIR": home}


def soffice_convert(data: bytes, extension: str, target: str) -> tuple[bytes | None, str]:
    """What LibreOffice makes of a file in the format `target` ("pdf", "doc"...), or None and the reason in Italian.
    A fresh profile and a fresh directory for each file, a deadline and the kill of everything it started; the
    directory goes with it."""
    if (program := soffice_path()) is None:
        return None, "convertitore non installato (LibreOffice)"
    with _SOFFICE_SLOTS, tempfile.TemporaryDirectory(prefix="daylex-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        (source := folder / f"input{extension}").write_bytes(data)
        if template := _profile_template(program):
            shutil.copytree(template, folder / "profile")
        done = guard.run([program, "--headless", "--norestore", "--nolockcheck",
                          f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--convert-to", target,
                          "--outdir", str(folder), str(source)], guard.SOFFICE_TIMEOUT_S, env=_soffice_env(tmp))
        made = folder / f"input.{target.split(':')[0]}"
        if done is None:
            return None, f"conversione interrotta dopo {guard.SOFFICE_TIMEOUT_S} secondi"
        if not made.is_file() or made.stat().st_size > guard.MAX_PART_BYTES:
            return None, "file danneggiato o non convertibile"
        return made.read_bytes(), ""


def convert(kind: str, name: str, data: bytes) -> Read:
    """A file LibreOffice can open, as a PDF part the caller reads: for the old formats (.doc, .xls, .ppt) and as
    the second try for any Office file the readers here could not parse."""
    pdf, reason = soffice_convert(data, _EXT.get(kind, ".bin"), "pdf")
    if pdf is None:
        return Read(notes=[f"{_LABEL.get(kind, 'File')}: {reason}"], complete=False)
    return Read(notes=["Convertito con LibreOffice in PDF per la lettura: impaginazione approssimativa"],
                parts=[(_stem(name) + ".pdf", "application/pdf", pdf)])


_READERS: dict[str, Callable[[str, bytes], Read]] = {
    "xlsx": _units("xlsx"), "pptx": _units("pptx"), "odt": _units("odt"), "ods": _units("ods"), "odp": _units("odp"),
    "rtf": _rtf, "html": _html, "xml": _xml, "csv": _csv, "txt": _txt, "eml": _mail, "m7m": _mail, "msg": _msg,
    "zip": _zip, "heic": _heic, "p7m": _p7m, "tsd": _tsd, "audio": _unreadable, "video": _unreadable,
    "dicom": _unreadable, "encrypted": _protected, "opc": _other_office, "pdf": _by_caller, "image": _by_caller,
}


def _capped(out: Read) -> Read:
    """The text within `guard.MAX_TEXT_CHARS`, cut at a line end, and a note when it was cut."""
    cut = False
    if out.units is not None:
        left, kept = guard.MAX_TEXT_CHARS, []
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
        out.notes.append(f"Testo troncato oltre {guard.MAX_TEXT_CHARS:,} caratteri".replace(",", "."))
        out.complete = False
    out.notes = list(dict.fromkeys(out.notes))
    return out


def read(kind: str, name: str, data: bytes) -> Read:
    """The text, the sheets or slides, the notes for the lawyer and the files inside, of a file `sniff` named. It never
    raises on a damaged or hostile file: that is a Read with a note and `complete` False."""
    if kind in _CONVERTIBLE and kind not in _READERS:
        return _capped(convert(kind, name, data))  # the old formats have no reader here: LibreOffice is the reader
    if (reader := _READERS.get(kind)) is None:
        return Read(notes=["formato non riconosciuto"], complete=False)
    label = _LABEL.get(kind, "File")
    try:
        out = reader(name, data)
    except Refused as e:
        return Read(notes=[str(e)], complete=False)
    except _UNREADABLE:
        out = _fallback(kind, name, data, label)
    except Exception:
        if kind not in _FOREIGN:
            raise
        out = Read(notes=[f"{label}: file danneggiato o troppo grande"], complete=False)
    return _capped(out)


def _fallback(kind: str, name: str, data: bytes, label: str) -> Read:
    """A file that did not parse: LibreOffice may still read it; otherwise the lawyer is told it is damaged."""
    if kind in _CONVERTIBLE:
        return convert(kind, name, data)
    return Read(notes=[f"{label}: file danneggiato o troppo grande"], complete=False)
