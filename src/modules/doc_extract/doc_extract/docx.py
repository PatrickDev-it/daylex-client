"""Word (.docx) as text, part by part: the body first, then headers, footers, notes and comments, each under a marker
line naming its part; a table is a marker line and its rows, cells joined by " | ". The text has sections, never
Word's pages, and a note says so. `markers` finds the lines written about the file rather than from its text."""

from __future__ import annotations

import io
import lzma
import re
import zipfile
import zlib
from collections.abc import Iterator
from xml.etree import ElementTree as ET

from . import guard
from .guard import Damaged, Read, Refused
from .locales import ENGLISH, Locale

__all__ = ["markers", "read", "tables"]

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
BODY = "word/document.xml"
_PARTS = ("header", "footer", "footnotes", "endnotes", "comments")
_BROKEN = (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, EOFError, OSError, ValueError, zlib.error,
           lzma.LZMAError, ET.ParseError)


def markers(locale: Locale = ENGLISH) -> re.Pattern[str]:
    """The lines `read` writes about the file, not from its text: the part a section comes from, a table, a note."""
    table, note = re.escape(locale.say("table")), re.escape(locale.say("note_or_comment"))
    return re.compile(rf"(?m)^\[(?:word/[^\]\n]+\.xml|{table}|{note} [^\]\n]+)\]$")


def _paragraph(p: ET.Element, loc: Locale) -> str:
    return "".join((n.text or "") if n.tag == W+"t" else "\t" if n.tag == W+"tab" else
                   "\n" if n.tag == W+"br" else
                   f" [{loc.say('note')} {n.get(W+'id', '?')}] " if n.tag in (W+"footnoteReference", W+"endnoteReference")
                   else "" for n in p.iter())


def _outer_paragraphs(node: ET.Element) -> Iterator[ET.Element]:
    """The paragraphs under `node` that no other paragraph holds, in document order. A paragraph's text already has
    the ones nested in it (a text box), so each is read once: reading them all again is quadratic in the nesting."""
    stack = list(reversed(node))
    while stack:
        n = stack.pop()
        if n.tag == W+"p":
            yield n
        else:
            stack.extend(reversed(n))


def _rows(table: ET.Element, loc: Locale) -> list[list[str]]:
    """A table's rows, each its cells' text: a cell of several paragraphs joined by " / "."""
    return [[" / ".join(_paragraph(p, loc) for p in _outer_paragraphs(cell)) for cell in row.findall(W+"tc")]
            for row in table.findall(W+"tr")]


def _part(archive: zipfile.ZipFile, name: str) -> ET.Element:
    """A Word part as a tree, a DTD refused before parsing (`guard.refuse_dtd`)."""
    data = archive.read(name)
    guard.refuse_dtd(data)
    return ET.fromstring(data)


def _limit(max_xml: int | None) -> int:
    return guard.limits().max_xml_bytes if max_xml is None else max_xml


def read(data: bytes, *, locale: Locale = ENGLISH, max_xml: int | None = None) -> Read:
    """The text of a .docx and its notes; `complete` is False when embedded content was left out. `max_xml` bounds
    the XML of the parts read together (default: `max_xml_bytes` of the limits in force, `guard.limits()`). A
    `Refused` or `Damaged` when it cannot."""
    try:
        return _read(data, locale, _limit(max_xml))
    except guard.Problem:
        raise
    except _BROKEN as e:
        raise Damaged("damaged", label="DOCX") from e


def _read(data: bytes, loc: Locale, max_xml: int) -> Read:
    sections = []
    notes = [loc.say("docx_sections")]
    complete = True
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if n == BODY or
                 (n.startswith("word/") and n.endswith(".xml") and n.split("/")[-1].startswith(_PARTS))]
        if BODY not in names:
            raise Damaged("no_body")
        if sum(archive.getinfo(n).file_size for n in names) > max_xml:
            raise Refused("xml_too_large")
        for name in sorted(names, key=lambda n: (n != BODY, n)):
            root = _part(archive, name)
            lines = []
            stack = [root]
            while stack:  # depth-first in document order, without recursion: nesting depth is the file's to choose
                node = stack.pop()
                if node.tag == W+"p":
                    if text := _paragraph(node, loc).strip():
                        lines.append(text)
                elif node.tag == W+"tbl":
                    lines.append(f"[{loc.say('table')}]")
                    lines.extend(" | ".join(row) for row in _rows(node, loc))
                elif node.tag != W+"del":
                    if node.tag in (W+"footnote", W+"endnote", W+"comment"):
                        lines.append(f"[{loc.say('note_or_comment')} {node.get(W+'id', '?')}]")
                    stack.extend(reversed(node))
            if lines:
                sections.append(f"[{name}]\n" + "\n".join(lines))
            if next(root.iter(W+"del"), None) is not None or next(root.iter(W+"ins"), None) is not None:
                notes.append(loc.say("docx_revisions"))
            if next(root.iter(W+"altChunk"), None) is not None:
                notes.append(loc.say("docx_altchunk"))
                complete = False
        if any(n.startswith(("word/media/", "word/embeddings/")) for n in archive.namelist()):
            notes.append(loc.say("images_objects"))
            complete = False
    return Read(text="\n\n".join(sections), notes=list(dict.fromkeys(notes)), complete=complete)


def tables(data: bytes, *, locale: Locale = ENGLISH, max_xml: int | None = None) -> list[list[list[str]]]:
    """The tables of the body in order, each as rows of cell texts: the n-th is the n-th table marker of the body in
    `read`'s text. A table inside a cell stays in that cell's text."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if BODY not in archive.namelist():
                raise Damaged("no_body")
            if archive.getinfo(BODY).file_size > _limit(max_xml):
                raise Refused("xml_too_large")
            root = _part(archive, BODY)
    except guard.Problem:
        raise
    except _BROKEN as e:
        raise Damaged("damaged", label="DOCX") from e
    found: list[list[list[str]]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.tag == W+"tbl":
            found.append(_rows(node, locale))
        elif node.tag not in (W+"p", W+"del"):
            stack.extend(reversed(node))
    return found
