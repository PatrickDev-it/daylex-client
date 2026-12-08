"""Round trips through LibreOffice (rfc/111): one document of known content (a body, a header, a footer, a footnote, hidden
text, a merged table cell, a checkbox, a picture) is written once as OpenDocument, saved by LibreOffice in every format it
writes, read back by `doc_extract` and held to the rule of rfc/105 and rfc/107 in one table: a person sees the text, the
file's hidden text stays between the hidden marks, a header and a footer are written once under their marker, and what is
not text is `omitted`, never an incomplete reading. A hand-built sample tests a reader against its author; the same words
through every format find the asymmetries between the readers. Skipped without LibreOffice; the version that ran is in
every failure."""

import functools
import os
import re
import struct
import subprocess
import zipfile
import zlib
from io import BytesIO
from typing import NamedTuple

import pytest

from doc_extract import ENGLISH, LibreOffice, formats
from doc_extract import samples as fx

REAL = LibreOffice(os.environ.get("SOFFICE") or None, os.environ.get("SOFFICE_PROFILE_TEMPLATE") or None)
pytestmark = pytest.mark.skipif(REAL.launcher() is None, reason="LibreOffice is not installed (set $SOFFICE)")

BODY, HIDDEN, NOTE, HEADER, FOOTER = "Body paragraph one.", "Hidden words", "Footnote text here.", "Running header", "Running footer"
MERGED, LEFT, RIGHT, AGREED = "Merged cell", "Left cell", "Right cell", "Agreed"
ODF_PICTURE = 'xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" xmlns:xlink="http://www.w3.org/1999/xlink"'
LOEXT = "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0"
SPAN = ' table:number-columns-spanned="2"'  # a cell over two columns, the second one covered


@functools.cache
def version() -> str:
    """The LibreOffice that ran, as it says itself: a divergence is only meaningful against it."""
    done = subprocess.run([REAL.launcher() or "soffice", "--version"], capture_output=True, text=True, timeout=120, check=False)
    return done.stdout.strip() or "LibreOffice (version unknown)"


def png() -> bytes:
    """A valid 8 x 8 PNG: LibreOffice loads it without a complaint (the shared sample's checksum is not valid)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\x00" + bytes([200, 40, 40]) * 8 for _ in range(8))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def with_picture(data: bytes, entry: str = "Pictures/logo.png") -> bytes:
    """An OpenDocument file with a picture in its package, listed in its manifest as an office program lists it."""
    with zipfile.ZipFile(BytesIO(data)) as archive:
        manifest = archive.read("META-INF/manifest.xml").decode()
    listed = f'<manifest:file-entry manifest:full-path="{entry}" manifest:media-type="image/png"/></manifest:manifest>'
    return fx.repack(data, {"META-INF/manifest.xml": manifest.replace("</manifest:manifest>", listed), entry: png()})


def _text_cell(text: str, extra: str = "") -> str:
    return f'<table:table-cell office:value-type="string"{extra}><text:p>{text}</text:p></table:table-cell>'


def writer() -> bytes:
    """The text document: every kind of content the rule speaks of, once."""
    styles = '<style:style style:name="Hid" style:family="text"><style:text-properties text:display="none"/></style:style>'
    master = ('<style:master-page style:name="Standard"><style:header><text:p>' + HEADER + "</text:p></style:header>"
              "<style:footer><text:p>" + FOOTER + "</text:p></style:footer></style:master-page>")
    body = (f"<office:text><text:p>{BODY}</text:p>"
            f'<text:p>Seen and <text:span text:style-name="Hid">{HIDDEN}</text:span> after.</text:p>'
            '<text:p>Anchor<text:note text:note-class="footnote"><text:note-citation>1</text:note-citation><text:note-body>'
            f"<text:p>{NOTE}</text:p></text:note-body></text:note> closes.</text:p>"
            '<table:table table:name="T1"><table:table-column table:number-columns-repeated="2"/>'
            f"<table:table-row>{_text_cell(MERGED, SPAN)}<table:covered-table-cell/></table:table-row>"
            f"<table:table-row>{_text_cell(LEFT)}{_text_cell(RIGHT)}</table:table-row></table:table>"
            f'<text:p>{AGREED}: <loext:content-control xmlns:loext="{LOEXT}" loext:checkbox="true" loext:checked="true" '
            'loext:checked-state="☒" loext:unchecked-state="☐">☒</loext:content-control></text:p>'
            f'<text:p><draw:frame {ODF_PICTURE} draw:name="logo" text:anchor-type="as-char" svg:width="1cm" svg:height="1cm">'
            '<draw:image xlink:href="Pictures/logo.png" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/>'
            "</draw:frame></text:p></office:text>")
    return with_picture(fx.odf("text", body, styles, master))


def calc() -> bytes:
    """The spreadsheet: a visible cell, a hidden column and row, a formula with its value, a merged cell, a header and a footer."""
    styles = '<style:style style:name="ta1" style:family="table" style:master-page-name="Default"/>'
    master = ('<style:master-page style:name="Default"><style:header><text:p>' + HEADER + "</text:p></style:header>"
              "<style:footer><text:p>" + FOOTER + "</text:p></style:footer></style:master-page>")
    number = '<table:table-cell office:value-type="float" office:value="42"><text:p>42</text:p></table:table-cell>'
    body = ('<office:spreadsheet><table:table table:name="Sheet1" table:style-name="ta1"><table:table-column/>'
            '<table:table-column table:visibility="collapse"/><table:table-column/>'
            f"<table:table-row>{_text_cell(BODY)}{_text_cell(HIDDEN)}{_text_cell(LEFT)}</table:table-row>"
            f'<table:table-row>{number}{_text_cell(RIGHT)}'
            '<table:table-cell table:formula="=[.A2]*2" office:value-type="float" office:value="84"><text:p>84</text:p>'
            "</table:table-cell></table:table-row>"
            f'<table:table-row table:visibility="collapse">{_text_cell(HIDDEN + " row")}</table:table-row>'
            f"<table:table-row>{_text_cell(MERGED, SPAN)}<table:covered-table-cell/></table:table-row>"
            "</table:table></office:spreadsheet>")
    return fx.odf("spreadsheet", body, styles, master)


def impress() -> bytes:
    """The presentation: a slide with a picture and speaker notes, and a hidden slide."""
    hidden = ('<style:style style:name="dp1" style:family="drawing-page"><style:drawing-page-properties '
              'presentation:visibility="hidden"/></style:style>')

    def frame(text: str) -> str:
        return f"<draw:frame><draw:text-box><text:p>{text}</text:p></draw:text-box></draw:frame>"

    picture = (f'<draw:frame {ODF_PICTURE} svg:width="2cm" svg:height="2cm"><draw:image xlink:href="Pictures/logo.png" '
               'xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame>')
    body = (f'<office:presentation><draw:page draw:name="one">{frame(BODY)}{picture}'
            f'<presentation:notes>{frame(NOTE)}</presentation:notes></draw:page>'
            f'<draw:page draw:name="two" draw:style-name="dp1">{frame(HIDDEN)}</draw:page></office:presentation>')
    return with_picture(fx.odf("presentation", body, hidden))


SOURCES = {"writer": (writer, ".odt"), "calc": (calc, ".ods"), "impress": (impress, ".odp")}


@functools.cache
def made(source: str, target: str) -> bytes:
    """The file LibreOffice saves the source document as in `target` (an extension, or extension:filter)."""
    build, extension = SOURCES[source]
    data = build()
    if target.split(":")[0] == extension.lstrip("."):  # its own format: LibreOffice saves it beside the source of that name
        data, extension = REAL.convert(data, extension, "f" + target), ".f" + target.lstrip(".")  # through the flat one
    return REAL.convert(data, extension, target)


def shown(out: formats.Read) -> str:
    """Everything the reading shows: its units (its text, when it has none) and the pages of the PDF an old format became."""
    inner = [formats.read("pdf", name, data, locale=ENGLISH).text for name, mime, data in out.parts if mime == "application/pdf"]
    return "\n".join([*(out.units if out.units is not None else [out.text]), *inner])


def marked(text: str) -> str:
    """The text with what is between the hidden marks taken out: what a reader gives as plainly seen."""
    return re.sub(r"\[hidden: [^\]]*\]", "", text)


# How a word of the document must come out of a reader (rfc/105): written once as a person sees it, kept between the
# hidden marks (the file hides it and says so), or not shown at all (the program that saved the file drew it away).
SEEN, MARKED, UNSEEN = "seen", "marked", "unseen"
HEAD, FOOT, BOX = f"[Header]\n{HEADER}", f"[Footer]\n{FOOTER}", f"{AGREED}: ☒"
SLIDE = f"Slide 2 (hidden)\n{HIDDEN}"  # a hidden slide is kept under its own heading, and noted
TEXT = {BODY: SEEN, NOTE: SEEN, MERGED: SEEN, LEFT: SEEN, RIGHT: SEEN, BOX: SEEN}
DOCUMENT = {**TEXT, HIDDEN: MARKED, HEAD: SEEN, FOOT: SEEN}  # a word processor's file: furniture under its markers
PAGE = {**TEXT, HIDDEN: UNSEEN, HEADER: SEEN, FOOTER: SEEN}  # what a person sees printed
SHEET = {BODY: SEEN, HIDDEN: MARKED, LEFT: SEEN, RIGHT: MARKED, "84": SEEN, MERGED: SEEN, HEAD: SEEN, FOOT: SEEN}
SLIDES = {BODY: SEEN, f"Speaker notes: {NOTE}": SEEN, SLIDE: SEEN}


class Row(NamedTuple):
    source: str  # the document LibreOffice saves
    target: str  # the format it saves it in
    strict: bool  # its namespaces renamed to the ones of Strict OOXML before it is read (LibreOffice writes only Transitional)
    omitted: tuple[str, ...]  # what `Read.omitted` must name (rfc/107)
    hides: bool  # the reading must say that something is hidden
    words: dict[str, str]


ROUND = [
    Row("writer", "doc", False, (), False, PAGE),
    Row("writer", "docx", False, ("image",), True, DOCUMENT),
    Row("writer", "docx", True, ("image",), True, DOCUMENT),
    Row("writer", "odt", False, ("image",), True, DOCUMENT),
    Row("writer", "rtf", False, ("image",), True, DOCUMENT),
    Row("writer", "html", False, ("image",), True, {**TEXT, HIDDEN: MARKED, HEADER: SEEN, FOOTER: SEEN}),
    Row("writer", "pdf", False, (), False, PAGE),
    Row("calc", "xls", False, (), False, {LEFT: SEEN, MERGED: SEEN, HIDDEN: UNSEEN, HEADER: SEEN, FOOTER: SEEN}),
    Row("calc", "xlsx", False, (), True, SHEET),
    Row("calc", "xlsx", True, (), True, SHEET),
    Row("calc", "ods", False, (), True, SHEET),
    Row("calc", "html", False, (), False, {BODY: SEEN, LEFT: SEEN, "84": SEEN, MERGED: SEEN, HIDDEN: UNSEEN}),
    Row("impress", "ppt", False, (), False, {BODY: SEEN, HIDDEN: UNSEEN}),
    Row("impress", "pptx", False, ("image",), True, SLIDES),
    Row("impress", "pptx", True, ("image",), True, SLIDES),
    Row("impress", "odp", False, ("image",), True, SLIDES),
]


def ident(row: Row) -> str:
    return f"{row.source}-{row.target}{'-strict' if row.strict else ''}"


def read_back(row: Row) -> formats.Read:
    """What `doc_extract` reads of the file LibreOffice saved: through its own converter when the format is an old one."""
    name = f"made.{row.target.split(':')[0]}"
    data = fx.strict(made(row.source, row.target)) if row.strict else made(row.source, row.target)
    kind = formats.sniff(name, data)
    assert kind is not None, f"{name} was not recognised ({version()})"
    return formats.read(kind, name, data, locale=ENGLISH, converter=REAL)


def divergences(row: Row, out: formats.Read) -> list[str]:
    """Where a reading departs from the rule, each as a sentence naming the word and what became of it."""
    text = shown(out)
    found = []
    for word, how in row.words.items():
        count = text.count(word)
        if how == SEEN and count != 1:
            found.append(f"{word!r} is written {count} times, not once")
        elif how == MARKED and (f"[hidden: {word}" not in text or word in marked(text)):
            found.append(f"{word!r} is not kept between the hidden marks")
        elif how == UNSEEN and count:
            found.append(f"{word!r} is shown")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
        found.append("a control character is written, which no person sees")
    if re.search(r"\[Note or comment [^\]]+\]\n(?:\[|\Z)", text):
        found.append("a note without text is written")
    if row.hides and not any("idden" in note for note in out.notes):
        found.append(f"nothing says that the file hides text: {out.notes}")
    if not out.complete:
        found.append(f"the reading is not complete: {out.notes}")
    if out.omitted != row.omitted:
        found.append(f"omitted is {out.omitted}, not {row.omitted}")
    return found


@pytest.mark.parametrize("row", ROUND, ids=ident)
def test_every_format_gives_the_one_rule_for_what_a_reader_shows(row):
    found = divergences(row, read_back(row))
    assert not found, f"{ident(row)} read by the rule of rfc/105 and rfc/107 ({version()}): " + "; ".join(found)


def test_the_version_that_ran_is_recorded(record_property):
    record_property("libreoffice", version())
    assert re.match(r"LibreOffice \d+\.\d+", version()), version()
