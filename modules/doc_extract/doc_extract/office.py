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
from decimal import ROUND_HALF_UP, Context, Decimal
from typing import NamedTuple
from xml.etree import ElementTree as ET

from . import guard
from .guard import Archive, Budget, Damaged, flow, local, xml_events, xml_tree
from .locales import Locale
from .marks import counter, superscript

Doc = tuple[list[str], list[str], bool]
_X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_ODF = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0", "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0", "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0",
        "presentation": "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0", "dc": "http://purl.org/dc/elements/1.1/",
        "svg": "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0",
        "style": "urn:oasis:names:tc:opendocument:xmlns:style:1.0"}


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
    root = xml_tree(archive.xml(path))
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
    root = xml_tree(archive.xml("xl/styles.xml"))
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


def _fixed(x: float, decimals: int, thousands: bool) -> str:
    """`x` to `decimals` places as Excel shows it: from its 15 significant digits, a half rounded away from zero, so
    0.125 shows 0.13 and 2.675 shows 2.68 where the binary value, rounded as it is stored, would give 0.12 and 2.67."""
    if abs(x) >= 1e15:  # past 15 digits there is no decimal part left to round
        return f"{x:,.{decimals}f}" if thousands else f"{x:.{decimals}f}"
    value = Decimal(format(x, ".15g")).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP,
                                                  Context(prec=decimals + 16))
    return f"{value:,f}" if thousands else f"{value:f}"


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
        shown = loc.number(_fixed(x, fmt.decimals, fmt.thousands))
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
    return " ".join(text.split())[:guard.limits().max_cell_chars]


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
    for event, si, parent in xml_events(archive.xml("xl/sharedStrings.xml")):
        if event == "end" and si.tag == _X + "si":
            strings.append(_runs(si)[:guard.limits().max_cell_chars])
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
            if text and at < guard.limits().max_cols:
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
    book = xml_tree(archive.xml("xl/workbook.xml"))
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
            lines = _sheet(archive.xml(path), shared, styles, date1904, budget, loc)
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
    deck = xml_tree(archive.xml("ppt/presentation.xml"))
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
        lines = _slide_lines(xml_tree(archive.xml(path)), loc)
        speaker = [t for kind, target in _rels(archive, path).values() if kind.endswith("/notesSlide")
                   and archive.has(target) for t in _slide_lines(xml_tree(archive.xml(target)), loc)]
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
    bound = guard.limits()
    for cell in row:
        if cell.tag not in (CELL, COVERED) or len(cells) >= bound.max_cols:
            continue
        text = _cell_text(cell, marks) if cell.tag == CELL else ""
        repeat = _count(cell.get(_COLS_REPEATED), bound.max_repeat if text else bound.max_cols)
        cells.extend([text] * min(repeat, bound.max_cols - len(cells)))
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
            rows.extend([cells] * (_count(node.get(_ROWS_REPEATED), guard.limits().max_repeat) if any(cells) else 1))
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
            times = _count(element.get(_ROWS_REPEATED), guard.limits().max_repeat) if any(cells) else 0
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
        notes.append(loc.say("repeated_rows", count=loc.count(guard.limits().max_repeat)))
    return units, notes


def _raised_styles(*roots: ET.Element) -> set[str]:
    """The text styles that set text raised: a text position of "super" or of a positive percentage ("33% 58%")."""
    raised = set()
    for root in roots:
        for style in root.iter(_q("style", "style")):
            for props in style.iter(_q("style", "text-properties")):
                position = (props.get(_q("style", "text-position")) or "").split()
                if position and (position[0] == "super" or re.fullmatch(r"[1-9]\d*(?:\.\d+)?%", position[0])):
                    raised.add(style.get(_q("style", "name"), ""))
    return raised


def _raise(body: ET.Element, raised: set[str]) -> None:
    """Writes the text of every span set raised in superscript (`marks.superscript`), in place, its tail as it is."""
    if not raised:
        return
    for span in body.iter(_q("text", "span")):
        if span.get(_q("text", "style-name")) in raised:
            span.text = superscript(span.text) if span.text else span.text
            for inner in span.iter():
                if inner is not span:
                    inner.text = superscript(inner.text) if inner.text else inner.text
                    inner.tail = superscript(inner.tail) if inner.tail else inner.tail


_ODF_FORMATS = {"1": "decimal", "a": "lowerLetter", "A": "upperLetter", "i": "lowerRoman", "I": "upperRoman"}
_ODF_GAPS = {"listtab": "\t", "space": " ", "nothing": ""}
_LIST, _ITEM, _NUMBER = _q("text", "list"), _q("text", "list-item"), _q("text", "number")
_OUTLINE = ""  # the headings' numbering (text:outline-style), keyed apart from every list style


class _ListLevel(NamedTuple):
    kind: str  # the format by Word's name (`marks.counter`), "bullet", or "" for a level that shows no number
    prefix: str
    suffix: str  # after the number; a bullet's character
    start: int
    shown: int  # how many levels the number shows, this one last: 2 writes "1.3"
    gap: str  # between the label and the text: a tab, a space or nothing


def _list_styles(*roots: ET.Element) -> dict[str, dict[int, _ListLevel]]:
    """Each list style's levels by name, and the headings' outline numbering under `_OUTLINE`."""
    styles: dict[str, dict[int, _ListLevel]] = {}
    numbered = (_q("text", "list-level-style-number"), _q("text", "outline-level-style"))
    for root in roots:
        for style in root.iter():
            if style.tag not in (_q("text", "list-style"), _q("text", "outline-style")):
                continue
            levels = styles.setdefault(_OUTLINE if style.tag == _q("text", "outline-style")
                                       else style.get(_q("style", "name"), ""), {})
            for spec in style:
                level = _count(spec.get(_q("text", "level")), 10)
                align = next(spec.iter(_q("style", "list-level-label-alignment")), None)
                gap = _ODF_GAPS.get(align.get(_q("text", "label-followed-by"), "listtab") if align is not None else "",
                                    " ")
                if spec.tag in numbered:
                    start = spec.get(_q("text", "start-value"), "1")
                    levels[level] = _ListLevel(_ODF_FORMATS.get(spec.get(_q("style", "num-format"), ""), ""),
                                               spec.get(_q("style", "num-prefix"), ""),
                                               spec.get(_q("style", "num-suffix"), ""),
                                               int(start) if start.isdigit() else 1,
                                               _count(spec.get(_q("text", "display-levels")), 10), gap)
                elif spec.tag == _q("text", "list-level-style-bullet"):
                    char = spec.get(_q("text", "bullet-char"), "")
                    # a symbol font's private character has no meaning as text: Word's bullets read "•" too
                    levels[level] = _ListLevel("bullet", "", char if char and not "" <= char <= "" else "•",
                                               1, 1, gap)
    return styles


def _label(levels: dict[int, _ListLevel], counts: dict[int, int], level: int) -> str:
    """The label of the paragraph at `level` once `counts` holds its number, its gap included; "" for none."""
    spec = levels.get(level)
    if spec is None:
        return ""
    if spec.kind == "bullet":
        return spec.suffix + spec.gap
    if not spec.kind:
        return spec.prefix + spec.suffix + spec.gap if spec.prefix or spec.suffix else ""
    shown = [counter(counts.get(k, levels[k].start if k in levels else 1),
                     levels[k].kind if k in levels and levels[k].kind not in ("", "bullet") else "decimal")
             for k in range(max(1, level - spec.shown + 1), level + 1)]
    return spec.prefix + ".".join(shown) + spec.suffix + spec.gap


def _count_at(counts: dict[int, int], level: int, value: int) -> None:
    """`level` now counts `value`; the levels below it start again."""
    counts[level] = value
    for deeper in [k for k in counts if k > level]:
        del counts[deeper]


def _labelled(paragraph: ET.Element, label: str) -> None:
    """`label` written before the paragraph's text, unless the file already holds its number (text:number)."""
    if label and next(paragraph.iter(_NUMBER), None) is None:
        paragraph.text = label + (paragraph.text or "")


def _list_numbers(body: ET.Element, styles: dict[str, dict[int, _ListLevel]]) -> None:
    """Writes before each list paragraph and numbered heading the label the word processor shows (1., a), Art. 3,
    1.2, •), in place: it is in the styles, not in the text. A list starts again unless it continues the one before it
    in the same style; deeper levels start again under each new item."""
    last: dict[str, dict[int, int]] = {}  # each style's counts as its last list left them
    headings: dict[int, int] = {}
    stack: list[tuple[ET.Element, str, int, dict[int, int]]] = [(body, "", 0, {})]
    while stack:  # in document order, without recursion: nesting depth is the file's to choose
        node, style, level, counts = stack.pop()
        if node.tag == _LIST:
            style = node.get(_q("text", "style-name")) or style
            if level == 0:
                going_on = (node.get(_q("text", "continue-numbering")) == "true"
                            or node.get(_q("text", "continue-list")) is not None)
                counts = last.get(style, {}) if going_on else {}
                last[style] = counts
            level += 1
        elif node.tag == _ITEM:
            first = next((c for c in node if c.tag in (T_P, T_H)), None)
            if first is not None:  # an item that only holds a deeper list counts at that level, not at this one
                levels = styles.get(style, {})
                given = node.get(_q("text", "start-value"), "")
                start = levels[level].start if level in levels else 1
                _count_at(counts, level, int(given) if given.isdigit() else counts.get(level, start - 1) + 1)
                _labelled(first, _label(levels, counts, level))
        elif node.tag == T_H and level == 0 and _OUTLINE in styles and node.get(_q("text", "is-list-header")) != "true":
            depth = _count(node.get(_q("text", "outline-level")), 10)
            outline = styles[_OUTLINE]
            if depth in outline:
                _count_at(headings, depth, headings.get(depth, outline[depth].start - 1) + 1)
                _labelled(node, _label(outline, headings, depth))
        if node.tag not in (T_P, T_H):  # under a paragraph is its text, a note's list left as written
            stack.extend((child, style, level, counts) for child in reversed(node))


def odf(kind: str, data: bytes, loc: Locale) -> Doc:
    """ODT as one flowing unit, ODS one unit per sheet, ODP one per slide with its notes."""
    archive = Archive(data)
    if not archive.has("content.xml"):
        raise Damaged("no_content")
    content = archive.xml("content.xml")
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
        styles = [root, *([xml_tree(archive.xml("styles.xml"))] if archive.has("styles.xml") else [])]
        _raise(body, _raised_styles(*styles))
        _list_numbers(body, _list_styles(*styles))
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
