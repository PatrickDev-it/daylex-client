"""Every kind of file a user adds to a case file (rfc/051), read by `doc_extract` in Italian, with LibreOffice where a
Daylex workstation or server keeps it. PDF and photos are read by `fascicolo` with the OCR worker in this language,
Word with its sections and tables through `read_docx` and `docx_tables`, every other format through `read`. Nothing
here imports `fascicolo`."""

from __future__ import annotations

import dataclasses
import functools
import os
import shutil
from pathlib import Path

from doc_extract import ITALIAN, MAX_DEPTH, MEDIA_TYPES, LibreOffice, Problem, Read, docx, mime_of, sniff
from doc_extract import read as _read

__all__ = ["ATTACHABLE", "LOCALE", "MARKER", "MAX_DEPTH", "OCR_PENDING", "Problem", "Read", "converter", "docx_tables",
           "mime_of", "read", "read_docx", "sniff", "soffice_path"]

# The note on a PDF whose scanned pages the OCR deadline left: the background reads them on (`continue_ocr`), and the
# model may ask for the urgent ones at once.
OCR_PENDING = "OCR in corso in sottofondo"
LOCALE = dataclasses.replace(ITALIAN, messages={
    **ITALIAN.messages,
    "ocr_pending": OCR_PENDING + ": {pages} pagine scansionate ancora da leggere; usare riesamina_allegato per pagine "
                   "urgenti"})
_MB = 1024 * 1024
MAX_DOCX_XML_BYTES = 60 * _MB  # the XML of a Word file's parts read together
SOFFICE_TIMEOUT_S = 120  # LibreOffice on a hostile file may never finish: it is killed, with what it started
# The files a user may add to a case file, by extension, with the media type the app sends: gen_dart writes it into
# the app's file picker, so the app never offers a file the server would not take.
ATTACHABLE = MEDIA_TYPES
# The lines the Word reader writes about the file, not from its text: never quoted as the document's words.
MARKER = docx.markers(LOCALE)


def soffice_path() -> str | None:
    """LibreOffice's launcher: $SOFFICE, the Daylex toolchain on a Windows workstation, then the PATH."""
    if (given := os.environ.get("SOFFICE")) and Path(given).is_file():
        return given
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Daylex" / "toolchains" / "libreoffice" / "program" / "soffice.exe"
    if os.environ.get("LOCALAPPDATA") and local.is_file():
        return str(local)
    return shutil.which("soffice") or shutil.which("libreoffice")


def _profile_template(program: str) -> str | None:
    """A LibreOffice profile started once and kept: $SOFFICE_PROFILE_TEMPLATE, else the Daylex toolchain's own beside
    the program."""
    beside = Path(program).parents[2] / "lo-profile-template" if len(Path(program).parents) > 2 else None
    given = os.environ.get("SOFFICE_PROFILE_TEMPLATE")
    found = next((p for p in (Path(given) if given else None, beside) if p is not None and (p / "user").is_dir()), None)
    return str(found) if found else None


@functools.cache
def _converter(program: str, profile_template: str | None) -> LibreOffice:
    """The one `LibreOffice` of a program and a profile: its conversion slots belong to the instance, so they limit
    every file this process converts only if every file goes through the same one."""
    return LibreOffice(program, profile_template, SOFFICE_TIMEOUT_S)


def converter() -> LibreOffice | None:
    """The LibreOffice this machine has, looked for at each call; None when it has none."""
    if (program := soffice_path()) is None:
        return None
    return _converter(program, _profile_template(program))


def read(kind: str, name: str, data: bytes) -> Read:
    """`doc_extract.read` in Italian, with this machine's LibreOffice."""
    return _read(kind, name, data, locale=LOCALE, converter=converter())


def read_docx(data: bytes) -> Read:
    """A Word file's text in sections under their part markers, and its notes; a `Problem` when it cannot be read."""
    return docx.read(data, locale=LOCALE, max_xml=MAX_DOCX_XML_BYTES)


def docx_tables(data: bytes) -> list[list[list[str]]]:
    """The tables of a Word file's body, the n-th being the n-th table marker of `read_docx` (rfc/047)."""
    return docx.tables(data, locale=LOCALE, max_xml=MAX_DOCX_XML_BYTES)
