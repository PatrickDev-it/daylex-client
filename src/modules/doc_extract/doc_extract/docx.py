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
from typing import Any, NamedTuple
from xml.etree import ElementTree as ET

from . import guard
from .guard import Damaged, Read, Refused
from .locales import ENGLISH, Locale
from .marks import counter, superscript

__all__ = ["markers", "read", "tables"]

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
BODY = "word/document.xml"
NUMBERING, STYLES = "word/numbering.xml", "word/styles.xml"
_PARTS = ("header", "footer", "footnotes", "endnotes", "comments")
_BROKEN = (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, EOFError, OSError, ValueError, zlib.error,
           lzma.LZMAError, ET.ParseError)


def markers(locale: Locale = ENGLISH) -> re.Pattern[str]:
    """The lines `read` writes about the file, not from its text: the part a section comes from, a table, a note."""
    table, note = re.escape(locale.say("table")), re.escape(locale.say("note_or_comment"))
    return re.compile(rf"(?m)^\[(?:word/[^\]\n]+\.xml|{table}|{note} [^\]\n]+)\]$")


# Content Word keeps beside the text it shows: text deleted, or moved away from here (it reads where it went), the
# fallback copy of a drawing that its first choice already holds, and the properties of a paragraph or a run.
_UNSHOWN = frozenset([W+"del", W+"moveFrom", MC+"Fallback", W+"pPr", W+"rPr"])
_SIGNS = {W+"tab": "\t", W+"ptab": "\t", W+"br": "\n", W+"cr": "\n", W+"noBreakHyphen": "-"}


def _val(node: ET.Element | None) -> str | None:
    return None if node is None else node.get(W+"val")


class _Level(NamedTuple):
    start: int
    kind: str  # Word's numFmt: decimal, lowerLetter, upperRoman, bullet, none...
    text: str  # "%1.", "Art. %1", "%1.%2": each %n the count of level n
    suffix: str  # what parts the number from the text
    style: str | None  # the paragraph style this level belongs to
    legal: bool  # every level's count in digits


def _level(lvl: ET.Element) -> _Level:
    start, legal = _val(lvl.find(W+"start")) or "0", lvl.find(W+"isLgl")
    return _Level(int(start) if start.isdigit() else 0, _val(lvl.find(W+"numFmt")) or "decimal",
                  _val(lvl.find(W+"lvlText")) or "", {"space": " ", "nothing": ""}.get(_val(lvl.find(W+"suff")) or "",
                                                                                    "\t"),
                  _val(lvl.find(W+"pStyle")), legal is not None and _val(legal) not in ("0", "false"))


class _Numbering:
    """The numbers Word writes before a list paragraph (1., a), Art. 3, II.2) and the runs it sets raised. Neither is
    in the paragraph's text: they come from the numbering and the styles, and Word counts the paragraphs in order, so
    one `_Numbering` reads one file's paragraphs in the order the file has them."""

    def __init__(self, numbering: ET.Element | None, styles: ET.Element | None) -> None:
        self.levels: dict[str, dict[int, _Level]] = {}
        self.lists: dict[str, tuple[str, dict[int, int]]] = {}  # a list: its definition, the counts it restarts at
        self.paragraph: dict[str, tuple[str | None, str | None, str | None]] = {}  # a style: list, level, parent
        self.raised: set[str] = set()  # the character styles set as superscript
        self.counts: dict[str, dict[int, int]] = {}
        self.next: dict[str, dict[int, int]] = {}
        self.started: set[str] = set()
        for node in numbering if numbering is not None else ():
            if node.tag == W+"abstractNum":
                self.levels[node.get(W+"abstractNumId", "")] = {
                    int(lvl.get(W+"ilvl", "0")): _level(lvl) for lvl in node.findall(W+"lvl")
                    if lvl.get(W+"ilvl", "0").isdigit()}
            elif node.tag == W+"num":
                starts = {int(o.get(W+"ilvl", "0")): int(v) for o in node.findall(W+"lvlOverride")
                          if o.get(W+"ilvl", "0").isdigit() and (v := _val(o.find(W+"startOverride")) or "").isdigit()}
                self.lists[node.get(W+"numId", "")] = (_val(node.find(W+"abstractNumId")) or "", starts)
        for style in styles if styles is not None else ():
            ident, props, run = style.get(W+"styleId", ""), style.find(W+"pPr"), style.find(W+"rPr")
            numbered = props.find(W+"numPr") if props is not None else None
            self.paragraph[ident] = (_val(numbered.find(W+"numId")) if numbered is not None else None,
                                     _val(numbered.find(W+"ilvl")) if numbered is not None else None,
                                     _val(style.find(W+"basedOn")))
            if style.get(W+"type") == "character" and run is not None and _val(run.find(W+"vertAlign")) == "superscript":
                self.raised.add(ident)

    def is_raised(self, run: ET.Element) -> bool:
        """Whether a run is set as superscript, by its own properties or by its character style."""
        props = run.find(W+"rPr")
        if props is None:
            return False
        direct = _val(props.find(W+"vertAlign"))
        return direct == "superscript" if direct else _val(props.find(W+"rStyle")) in self.raised

    def label(self, p: ET.Element) -> str:
        """The number Word shows before paragraph `p` with what follows it, "" when it has none; counted either way."""
        props = p.find(W+"pPr")
        own = _val(props.find(W+"pStyle")) if props is not None else None
        numbered = props.find(W+"numPr") if props is not None else None
        ident = _val(numbered.find(W+"numId")) if numbered is not None else None
        depth = _val(numbered.find(W+"ilvl")) if numbered is not None else None
        style, seen = own, set()
        while style and style not in seen and (ident is None or depth is None):  # a style takes its parent's list
            seen.add(style)
            listed, level, style = self.paragraph.get(style, (None, None, None))
            ident, depth = listed if ident is None else ident, level if depth is None else depth
        if not ident or ident not in self.lists:
            return ""
        abstract, starts = self.lists[ident]
        levels = self.levels.get(abstract, {})
        if depth is None or not depth.isdigit():
            depth = next((str(i) for i, lv in levels.items() if own and lv.style == own), "0")
        at = int(depth)
        if at not in levels:
            return ""
        counts, pending = self.counts.setdefault(abstract, {}), self.next.setdefault(abstract, {})
        if ident not in self.started:  # a list that restarts its definition's count does so where it is first used
            self.started.add(ident)
            pending.update(starts)
        counts[at] = pending.pop(at) if at in pending else counts.get(at, levels[at].start - 1) + 1
        for deeper in [k for k in counts if k > at]:
            del counts[deeper]
        level = levels[at]
        if level.kind == "bullet":
            return "•" + level.suffix
        if level.kind == "none":
            return ""

        def count(m: re.Match[str]) -> str:
            k = int(m[1]) - 1
            shown = levels.get(k, level)
            return counter(counts.get(k, shown.start), "decimal" if level.legal else shown.kind)

        text = re.sub(r"%([1-9])", count, level.text)
        return text + level.suffix if text else ""


def _paragraph(p: ET.Element, loc: Locale, numbering: _Numbering) -> str:
    """A paragraph's text as Word shows it, without its list number: a raised run's digits as superscripts, a nested
    paragraph (a text box's) on a line of its own."""
    out: list[str] = []
    stack = [(p, False)]
    while stack:  # in document order, without recursion: nesting depth is the file's to choose
        node, raised = stack.pop()
        tag = node.tag
        if tag in _UNSHOWN:
            continue
        if tag == W+"t":
            out.append(superscript(node.text or "") if raised else node.text or "")
        elif tag in _SIGNS:
            out.append(_SIGNS[tag])
        elif tag in (W+"footnoteReference", W+"endnoteReference"):
            out.append(f" [{loc.say('note')} {node.get(W+'id', '?')}] ")
        else:
            if tag == W+"p" and node is not p:
                out.append("\n")
            raised = numbering.is_raised(node) if tag == W+"r" else raised
            stack.extend((child, raised) for child in reversed(node))
    return "".join(out)


def _outer_paragraphs(node: ET.Element) -> Iterator[ET.Element]:
    """The paragraphs under `node` that no other paragraph holds, in document order. A paragraph's text already has
    the ones nested in it (a text box), so each is read once: reading them all again is quadratic in the nesting."""
    stack = list(reversed(node))
    while stack:
        n = stack.pop()
        if n.tag == W+"p":
            yield n
        elif n.tag not in _UNSHOWN:
            stack.extend(reversed(n))


def _line(p: ET.Element, loc: Locale, numbering: _Numbering) -> str:
    """A paragraph as a reader sees it: its list number, then its text; "" when it has no text."""
    label, text = numbering.label(p), _paragraph(p, loc, numbering).strip()
    return label + text if text else ""


def _rows(table: ET.Element, loc: Locale, numbering: _Numbering) -> list[list[str]]:
    """A table's rows, each its cells' text: a cell of several paragraphs joined by " / "."""
    return [[" / ".join(_line(p, loc, numbering) for p in _outer_paragraphs(cell)) for cell in row.findall(W+"tc")]
            for row in table.findall(W+"tr")]


def _walk(root: ET.Element, loc: Locale, numbering: _Numbering) -> Iterator[tuple[str, Any]]:
    """A part in document order: ("p", a paragraph's line), ("tbl", a table's rows), ("note", a note's id)."""
    stack = [root]
    while stack:  # depth-first in document order, without recursion: nesting depth is the file's to choose
        node = stack.pop()
        if node.tag == W+"p":
            yield "p", _line(node, loc, numbering)
        elif node.tag == W+"tbl":
            yield "tbl", _rows(node, loc, numbering)
        elif node.tag not in _UNSHOWN:
            if node.tag in (W+"footnote", W+"endnote", W+"comment"):
                yield "note", node.get(W+"id", "?")
            stack.extend(reversed(node))


def _numbering(archive: zipfile.ZipFile) -> _Numbering:
    """The file's list numbers and raised styles, from its numbering and its styles when it has them."""
    present = set(archive.namelist())
    return _Numbering(*(_part(archive, name) if name in present else None for name in (NUMBERING, STYLES)))


def _part(archive: zipfile.ZipFile, name: str) -> ET.Element:
    """A Word part as a tree, a DTD refused before parsing (`guard.refuse_dtd`)."""
    data = archive.read(name)
    guard.refuse_dtd(data)
    return ET.fromstring(data)


def _bound(archive: zipfile.ZipFile, names: list[str], max_xml: int) -> None:
    """Refuses the parts named past `max_xml`, counted with the numbering and the styles they are read with."""
    present = set(archive.namelist())
    if sum(archive.getinfo(n).file_size for n in {*names, NUMBERING, STYLES} & present) > max_xml:
        raise Refused("xml_too_large")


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
        _bound(archive, names, max_xml)
        numbering = _numbering(archive)
        for name in sorted(names, key=lambda n: (n != BODY, n)):
            lines = []
            root = _part(archive, name)
            for kind, found in _walk(root, loc, numbering):
                if kind == "p" and found:
                    lines.append(found)
                elif kind == "tbl":
                    lines.append(f"[{loc.say('table')}]")
                    lines.extend(" | ".join(row) for row in found)
                elif kind == "note":
                    lines.append(f"[{loc.say('note_or_comment')} {found}]")
            if lines:
                sections.append(f"[{name}]\n" + "\n".join(lines))
            if any(next(root.iter(W+tag), None) is not None for tag in ("del", "ins", "moveFrom")):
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
            _bound(archive, [BODY], _limit(max_xml))
            root, numbering = _part(archive, BODY), _numbering(archive)
    except guard.Problem:
        raise
    except _BROKEN as e:
        raise Damaged("damaged", label="DOCX") from e
    return [found for kind, found in _walk(root, locale, numbering) if kind == "tbl"]
