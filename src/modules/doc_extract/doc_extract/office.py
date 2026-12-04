"""Spreadsheets, slides and OpenDocument as a person sees them: XLSX, PPTX, ODT, ODS, ODP. Every reader returns
(units, notes, complete) and walks the XML without recursion, through `guard`'s limits: a sheet is streamed a row at
a time and each row dropped once written, so a workbook costs its text, not its size. Numbers, dates and truth
values are written the way the caller's `Locale` writes them."""

from __future__ import annotations

import datetime
import math
import posixpath
import re
import sys
from collections.abc import Iterator
from typing import NamedTuple
from xml.etree import ElementTree as ET

from . import guard
from .guard import Archive, Budget, Damaged, flow, local, xml_events, xml_tree
from .locales import Locale

Doc = tuple[list[str], list[str], bool]
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_ODF = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
        "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0", "dc": "http://purl.org/dc/elements/1.1/",
        "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"}


def _q(prefix: str, name: str) -> str:
    return f"{{{_ODF[prefix]}}}{name}"


T_P, T_H, T_NOTE, T_TRACKED = _q("text", "p"), _q("text", "h"), _q("text", "note"), _q("text", "tracked-changes")
TABLE, ROW, CELL, COVERED = (_q("table", n) for n in ("table", "table-row", "table-cell", "covered-table-cell"))
PAGE, NOTES, BODY = _q("draw", "page"), _q("presentation", "notes"), _q("office", "body")
_ODF_SKIP = frozenset([_q("text", "note-citation"), _q("dc", "creator"), _q("dc", "date"), _q("svg", "title"),
                       _q("svg", "desc"), T_TRACKED])
_ROWS_REPEATED, _COLS_REPEATED = _q("table", "number-rows-repeated"), _q("table", "number-columns-repeated")
_VALUES = tuple(_q("office", n) for n in ("string-value", "value", "date-value", "time-value", "boolean-value"))


def _odf_marks(loc: Locale) -> guard.Marks:
    return {_q("text", "tab"): ("\t", ""), _q("text", "line-break"): ("\n", ""), _q("text", "s"): (" ", ""),
            T_NOTE: (f" [{loc.say('note')}: ", "]"), _q("office", "annotation"): (f" [{loc.say('comment')}: ", "]")}


def _target(base: str, target: str) -> str:
    """A relationship's target as an archive path: from the root when it starts with "/", else from its part."""
    return posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(base, target))


def _rels(archive: Archive, part: str) -> dict[str, tuple[str, str]]:
    """Id -> (type, archive path) of the relationships a part declares, the external ones left out."""
    base, _, leaf = part.rpartition("/")
    path = f"{base}/_rels/{leaf}.rels" if base else f"_rels/{leaf}.rels"
    if not archive.has(path):
        return {}
    root = xml_tree(archive.read(path, guard.MAX_XML_BYTES))
    return {r.get("Id", ""): (r.get("Type", ""), _target(base, r.get("Target", ""))) for r in root
            if r.tag == _PKG + "Relationship" and r.get("TargetMode") != "External"}


def _outer(node: ET.Element, tags: frozenset[str]) -> Iterator[ET.Element]:
    """The elements of these tags under `node` that no other of them holds, in document order: the text of one
    already has the ones nested in it, so each is read once."""
    stack = list(reversed(node))
    while stack:
        n = stack.pop()
        if n.tag in tags:
            yield n
        else:
            stack.extend(reversed(n))


def _count(value: str | None, cap: int) -> int:
    try:
        return max(1, min(int(value or 1), cap))
    except ValueError:
        return 1


# ---- XLSX ----------------------------------------------------------------------------------------------------------

class _Fmt(NamedTuple):
    kind: str  # "general", "number", "date", "time" or "datetime"
    decimals: int | None = None
    thousands: bool = False
    percent: bool = False
    euro: bool = False


_BUILTIN = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 37: "#,##0", 38: "#,##0", 39: "#,##0.00",
            40: "#,##0.00", 41: "#,##0", 42: "#,##0", 43: "#,##0.00", 44: "#,##0.00", 14: "dd/mm/yyyy", 15: "d-mmm-yy",
            16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM", 19: "h:mm:ss AM/PM", 20: "h:mm", 21: "h:mm:ss",
            22: "dd/mm/yyyy h:mm", 45: "mm:ss", 46: "[h]:mm:ss", 47: "mm:ss.0"}
_BUILTIN.update({i: "dd/mm/yyyy" for i in (*range(27, 37), *range(50, 59))})
_QUOTED = re.compile(r'"[^"]*"|\\.|_.|\*.|\[[^\]]*\]')


def _classify(code: str) -> _Fmt:
    """What a number format code makes of a number: a date, a time, an amount with so many decimals, or nothing."""
    section = _QUOTED.sub("", code).split(";")[0]
    low = section.lower()
    elapsed = re.search(r"\[(?:h+|m+|s+)\]", code, re.IGNORECASE) is not None
    time = elapsed or re.search(r"[hs]", low) is not None
    date = re.search(r"[dy]", low) is not None or ("m" in low and not time)
    if date or time:
        return _Fmt("datetime" if date and time else "date" if date else "time")
    found = re.search(r"\.([0#?]+)", section)
    decimals = len(found[1]) if found else 0 if re.search(r"[0#]", section) else None
    return _Fmt("general" if decimals is None else "number", decimals, re.search(r"[#0?],[#0?]", section) is not None,
                "%" in section, "€" in code)


def _styles(archive: Archive) -> list[_Fmt]:
    """The number format of each cell style, in the order cells name them."""
    if not archive.has("xl/styles.xml"):
        return []
    root = xml_tree(archive.read("xl/styles.xml", guard.MAX_XML_BYTES))
    codes = {int(n.get("numFmtId", -1)): n.get("formatCode", "") for e in root if e.tag == _X + "numFmts" for n in e
             if n.get("numFmtId", "").isdigit()}
    formats: list[_Fmt] = []
    for group in (e for e in root if e.tag == _X + "cellXfs"):
        for xf in group:
            ident = int(xf.get("numFmtId", 0)) if xf.get("numFmtId", "0").isdigit() else 0
            code = codes.get(ident) or _BUILTIN.get(ident, "")
            formats.append(_classify(code) if code else _Fmt("general"))
    return formats


def _general(x: float, loc: Locale) -> str:
    """A number as Excel's General shows it, with the locale's decimal separator."""
    if x == math.floor(x) and abs(x) < 1e15:
        return str(int(x))
    return format(x, ".15g").replace(".", loc.decimal)


def _when(x: float, fmt: _Fmt, date1904: bool, loc: Locale) -> str:
    """A serial date and time as the locale writes a date, and hh:mm."""
    days = math.floor(x)
    if not 0 <= x < 2_958_466:
        return _general(x, loc)
    seconds = round((x - days) * 86400)
    clock = f"{seconds // 3600 % 24:02d}:{seconds % 3600 // 60:02d}"
    if fmt.kind == "time":
        return clock
    base = datetime.date(1904, 1, 1) if date1904 else datetime.date(1899, 12, 30)
    day = base + datetime.timedelta(days=days)
    text = loc.day(str(day.year), f"{day.month:02d}", f"{day.day:02d}")
    return f"{text} {clock}" if fmt.kind == "datetime" and seconds else text


def _number(text: str, fmt: _Fmt, date1904: bool, loc: Locale) -> str:
    try:
        x = float(text)
    except ValueError:
        return text
    if not math.isfinite(x):
        return text
    if fmt.kind in ("date", "time", "datetime"):
        return _when(x, fmt, date1904, loc)
    if fmt.percent:
        x *= 100
    if fmt.decimals is None:
        shown = _general(x, loc)
    else:
        shown = loc.number(f"{x:,.{fmt.decimals}f}" if fmt.thousands else f"{x:.{fmt.decimals}f}")
    return shown + ("%" if fmt.percent else "") + (" €" if fmt.euro else "")


def _runs(node: ET.Element) -> str:
    """The text of a string item: its own runs, the phonetic guide (rPh) left out."""
    return "".join(t.text or "" for n in node for t in ([n] if n.tag == _X + "t" else n if n.tag == _X + "r" else ())
                   if t.tag == _X + "t")


def _cell(c: ET.Element, shared: list[str], styles: list[_Fmt], date1904: bool, loc: Locale) -> str:
    kind = c.get("t", "n")
    value = next((v.text or "" for v in c if v.tag == _X + "v"), "")
    if kind == "inlineStr":
        text = "".join(_runs(i) for i in c if i.tag == _X + "is")
    elif kind == "s":
        text = shared[int(value)] if value.isdigit() and int(value) < len(shared) else ""
    elif kind == "b":
        text = loc.true if value == "1" else loc.false if value == "0" else ""
    elif kind == "d":
        text = re.sub(r"(\d{4})-(\d\d)-(\d\d).*", lambda m: loc.day(m[1], m[2], m[3]), value)
    elif kind in ("str", "e"):
        text = value
    else:
        style = c.get("s", "0")
        fmt = styles[int(style)] if style.isdigit() and int(style) < len(styles) else _Fmt("general")
        text = _number(value, fmt, date1904, loc) if value else ""
    return " ".join(text.split())[:guard.MAX_CELL_CHARS]


def _column(ref: str) -> int:
    """The 0-based column of "B3"; -1 when the reference is not one."""
    letters = re.match(r"[A-Za-z]{1,3}", ref)
    if letters is None:
        return -1
    n = 0
    for ch in letters[0].upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _shared(archive: Archive) -> list[str]:
    if not archive.has("xl/sharedStrings.xml"):
        return []
    strings: list[str] = []
    for event, si, parent in xml_events(archive.read("xl/sharedStrings.xml", guard.MAX_XML_BYTES)):
        if event == "end" and si.tag == _X + "si":
            strings.append(_runs(si)[:guard.MAX_CELL_CHARS])
            if parent is not None:
                del parent[-1]
    return strings


def _sheet(data: bytes, shared: list[str], styles: list[_Fmt], date1904: bool, budget: Budget, loc: Locale) -> list[str]:
    """A sheet's rows as ";"-separated lines, the empty cells at the end of a row left out, the empty rows too."""
    lines: list[str] = []
    row: list[tuple[int, str]] = []
    for event, element, parent in xml_events(data):
        if event != "end" or parent is None:
            continue
        if element.tag == _X + "c":
            text = _cell(element, shared, styles, date1904, loc)
            at = _column(element.get("r", ""))
            at = row[-1][0] + 1 if at < 0 and row else max(at, 0)
            if text and at < guard.MAX_COLS:
                if not budget.take("", 1):
                    break
                row.append((at, text))
            del parent[-1]
        elif element.tag == _X + "row":
            pieces, last = [], None
            for position, text in sorted(row):
                pieces += [";" * (position if last is None else position - last), text]
                last = position
            row, line = [], "".join(pieces)
            if line and not budget.take(line):
                break
            if line:
                lines.append(line)
            del parent[-1]
    return lines


def xlsx(data: bytes, loc: Locale) -> Doc:
    """One unit per sheet, its heading and its rows. Dates are the cells whose style says so."""
    archive = Archive(data)
    if not archive.has("xl/workbook.xml"):
        raise Damaged("no_workbook")
    book = xml_tree(archive.read("xl/workbook.xml", guard.MAX_XML_BYTES))
    date1904 = any(e.get("date1904") in ("1", "true") for e in book if e.tag == _X + "workbookPr")
    rels = _rels(archive, "xl/workbook.xml")
    shared, styles, budget = _shared(archive), _styles(archive), Budget()
    units: list[str] = []
    notes: list[str] = []
    complete = True
    hidden = []
    for sheets in (e for e in book if e.tag == _X + "sheets"):
        for sheet in sheets:
            name = sheet.get("name", "?")
            kind, path = rels.get(sheet.get(_R + "id", ""), ("", ""))
            if sheet.get("state") in ("hidden", "veryHidden"):
                hidden.append(name)
            if not kind.endswith("/worksheet") or not archive.has(path):
                notes.append(loc.say("sheet_unread", name=name))
                complete = False
                continue
            lines = _sheet(archive.read(path, guard.MAX_XML_BYTES), shared, styles, date1904, budget, loc)
            units.append(loc.say("sheet_hidden" if name in hidden else "sheet", name=name) + "\n" +
                         ("\n".join(lines) if lines else loc.say("sheet_empty")))
            if budget.cut:
                notes.append(loc.say("sheets_cut", name=name))
                complete = False
                break
    if not units:
        raise Damaged("no_sheet")
    if hidden:
        notes.append(loc.say("hidden_sheets", names=", ".join(hidden)))
    names = archive.names()
    if any(n.startswith(("xl/comments", "xl/threadedComments")) for n in names):
        notes.append(loc.say("cell_comments"))
        complete = False
    if any(n.startswith(("xl/drawings/", "xl/charts/", "xl/media/", "xl/embeddings/")) for n in names):
        notes.append(loc.say("charts_objects"))
        complete = False
    return units, list(dict.fromkeys(notes)), complete


# ---- PPTX ----------------------------------------------------------------------------------------------------------

_A_MARKS: guard.Marks = {_A + "br": ("\n", ""), _A + "tab": ("\t", "")}


def _is_slide_number(e: ET.Element) -> bool:
    return e.tag == _A + "fld" and e.get("type", "").startswith("slidenum")


def _placeholder(shape: ET.Element) -> str:
    holder = shape.find(f"{_P}nvSpPr/{_P}nvPr/{_P}ph")
    return holder.get("type", "") if holder is not None else ""


def _slide_lines(root: ET.Element, loc: Locale) -> list[str]:
    """The paragraphs and tables of a slide or its notes in document order, the slide number and the date left out."""
    lines: list[str] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.tag == _A + "p":
            if text := flow(node, _A_MARKS, _is_slide_number).strip():
                lines.append(text)
        elif node.tag == _A + "tbl":
            lines.append(f"[{loc.say('table')}]")
            for row in (r for r in node if r.tag == _A + "tr"):
                lines.append(" | ".join(" / ".join(flow(p, _A_MARKS).strip() for p in _outer(cell, frozenset([_A + "p"])))
                                        for cell in row if cell.tag == _A + "tc"))
        elif not (node.tag == _P + "sp" and _placeholder(node) in ("sldNum", "dt")) and local(node.tag) != "Fallback":
            stack.extend(reversed(node))
    return lines


def _slide(number: int, lines: list[str], spoken: list[str], loc: Locale) -> str:
    text = loc.say("slide", number=number) + "\n" + "\n".join(lines or [loc.say("slide_empty")])
    return text + ("\n" + loc.say("speaker_notes", notes=" ".join(spoken)) if spoken else "")


def pptx(data: bytes, loc: Locale) -> Doc:
    """One unit per slide, in the order presentation.xml gives, with its speaker notes."""
    archive = Archive(data)
    if not archive.has("ppt/presentation.xml"):
        raise Damaged("no_presentation")
    deck = xml_tree(archive.read("ppt/presentation.xml", guard.MAX_XML_BYTES))
    rels = _rels(archive, "ppt/presentation.xml")
    order = [rels[s.get(_R + "id", "")][1] for e in deck if e.tag == _P + "sldIdLst" for s in e
             if s.get(_R + "id", "") in rels]
    units: list[str] = []
    notes: list[str] = []
    budget = Budget()
    for number, path in enumerate(order, 1):
        if not archive.has(path):
            notes.append(loc.say("slide_missing", number=number))
            continue
        lines = _slide_lines(xml_tree(archive.read(path, guard.MAX_XML_BYTES)), loc)
        speaker = [t for kind, target in _rels(archive, path).values() if kind.endswith("/notesSlide")
                   and archive.has(target) for t in _slide_lines(xml_tree(archive.read(target, guard.MAX_XML_BYTES)), loc)]
        text = _slide(number, lines, speaker, loc)
        if not budget.take(text):
            notes.append(loc.say("slides_cut", number=number - 1))
            break
        units.append(text)
    if not units:
        raise Damaged("no_slide")
    complete = not notes
    if any(n.startswith(("ppt/media/", "ppt/embeddings/", "ppt/charts/")) for n in archive.names()):
        notes.append(loc.say("charts_objects"))
        complete = False
    return units, notes, complete


# ---- OpenDocument --------------------------------------------------------------------------------------------------

def _paragraph(p: ET.Element, marks: guard.Marks) -> str:
    return flow(p, marks, lambda e: e.tag in _ODF_SKIP).strip()


def _cell_text(cell: ET.Element, marks: guard.Marks) -> str:
    text = " ".join(t for p in _outer(cell, frozenset([T_P, T_H])) if (t := _paragraph(p, marks)))
    return text or next((v for a in _VALUES if (v := cell.get(a))), "")


def _cells(row: ET.Element, marks: guard.Marks) -> list[str]:
    """A row's cells in their columns: a run of empty ones stays as long as it is, up to Excel's last column."""
    cells: list[str] = []
    for cell in row:
        if cell.tag not in (CELL, COVERED) or len(cells) >= guard.MAX_COLS:
            continue
        text = _cell_text(cell, marks) if cell.tag == CELL else ""
        repeat = _count(cell.get(_COLS_REPEATED), guard.MAX_REPEAT if text else guard.MAX_COLS)
        cells.extend([text] * min(repeat, guard.MAX_COLS - len(cells)))
    while cells and not cells[-1]:
        cells.pop()
    return cells


def _table_rows(table: ET.Element, marks: guard.Marks) -> list[list[str]]:
    rows: list[list[str]] = []
    stack = list(reversed(table))
    while stack:
        node = stack.pop()
        if node.tag == ROW:
            cells = _cells(node, marks)
            rows.extend([cells] * (_count(node.get(_ROWS_REPEATED), guard.MAX_REPEAT) if any(cells) else 1))
        elif node.tag != TABLE:
            stack.extend(reversed(node))
    return rows


def _blocks(node: ET.Element, flags: set[str], loc: Locale, marks: guard.Marks) -> list[str]:
    """The paragraphs and tables under `node` in order; what a slide keeps for its notes is left to the caller."""
    lines: list[str] = []
    stack = [node]
    while stack:
        n = stack.pop()
        if n.tag in (T_P, T_H):
            if text := _paragraph(n, marks):
                lines.append(text)
        elif n.tag == TABLE:
            lines.append(f"[{loc.say('table')}]")
            lines.extend(" | ".join(row) for row in _table_rows(n, marks) if any(row))
        elif n.tag == T_TRACKED:
            flags.add(loc.say("tracked_changes"))
        elif n.tag != NOTES or n is node:  # a slide's notes are read on their own, from the notes element itself
            stack.extend(reversed(n))
    return lines


def _ods(content: bytes, loc: Locale) -> tuple[list[str], list[str]]:
    """The sheets, streamed: a row is written when it ends and dropped, so a million rows are never in memory."""
    marks = _odf_marks(loc)
    units: list[str] = []
    notes: list[str] = []
    budget = Budget()
    nesting = 0
    name, capped = "", False
    lines: list[str] = []
    for event, element, parent in xml_events(content):
        if element.tag == TABLE:
            nesting += 1 if event == "start" else -1
            if event == "start" and nesting == 1:
                name, lines = element.get(_q("table", "name"), "?"), []
            elif event == "end" and nesting == 0:
                units.append(loc.say("sheet", name=name) + "\n" + ("\n".join(lines) if lines else loc.say("sheet_empty")))
                if parent is not None:
                    del parent[-1]
        elif event == "end" and element.tag == ROW and nesting == 1:
            cells = _cells(element, marks)
            line = ";".join(cells)
            times = _count(element.get(_ROWS_REPEATED), guard.MAX_REPEAT) if any(cells) else 0
            capped = capped or _count(element.get(_ROWS_REPEATED), sys.maxsize) > times > 0
            for _ in range(times):
                if not budget.take(line, sum(map(bool, cells))):
                    break
                lines.append(line)
            if parent is not None:
                del parent[-1]
        if budget.cut:
            notes.append(loc.say("sheets_cut", name=name))
            units.append(loc.say("sheet", name=name) + "\n" + "\n".join(lines))
            break
    if capped:
        notes.append(loc.say("repeated_rows", count=loc.count(guard.MAX_REPEAT)))
    return units, notes


def odf(kind: str, data: bytes, loc: Locale) -> Doc:
    """ODT as one flowing unit, ODS one unit per sheet, ODP one per slide with its notes."""
    archive = Archive(data)
    if not archive.has("content.xml"):
        raise Damaged("no_content")
    content = archive.read("content.xml", guard.MAX_XML_BYTES)
    flags: set[str] = set()
    notes: list[str] = []
    if kind == "ods":
        units, notes = _ods(content, loc)
    else:
        marks = _odf_marks(loc)
        root = xml_tree(content)
        body = next((b[0] for b in root if b.tag == BODY and len(b)), None)
        if body is None:
            raise Damaged("no_body")
        if kind == "odp":
            units = []
            for number, page in enumerate((n for n in body if n.tag == PAGE), 1):
                spoken = [t for n in page if n.tag == NOTES for t in _blocks(n, flags, loc, marks)]
                units.append(_slide(number, _blocks(page, flags, loc, marks), spoken, loc))
        else:
            units = ["\n".join(_blocks(body, flags, loc, marks))]
    if not units:
        raise Damaged("nothing_readable")
    complete = not notes
    if any(n.startswith(("Pictures/", "Object ")) for n in archive.names()):
        notes.append(loc.say("charts_objects"))
        complete = False
    return units, [*notes, *sorted(flags)], complete
