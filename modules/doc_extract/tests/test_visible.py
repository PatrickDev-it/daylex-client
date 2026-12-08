"""One rule for what a reader shows (rfc/105), asserted for every format in one table: what a person sees is the text,
what the file hides stays in it between the hidden marks and is noted, the headers and footers a page repeats are
written once each under their marker, and what is not text (a picture, a chart) is `omitted`, never an incomplete
reading (rfc/107). A format that wrote its hidden text another way, or not at all, fails its row."""

import pytest

from doc_extract import ENGLISH, ITALIAN, Locale, formats, marks, markup, rtf
from doc_extract import samples as fx

W = fx.W_NS
HIDDEN_NOTE = "Hidden text present: kept and marked as hidden; check the original"


def _part(root: str, text: str) -> str:
    return f"<w:{root} {W}><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:{root}>"


def _docx() -> bytes:
    body = '<w:p><w:r><w:t>Visibile</w:t></w:r><w:r><w:rPr><w:vanish/></w:rPr><w:t xml:space="preserve"> segreto</w:t></w:r></w:p>'
    return fx.docx(body, ("word/header1.xml", _part("hdr", "Alto")), ("word/header2.xml", _part("hdr", "Alto")),  # a first page's
                   ("word/footer1.xml", _part("ftr", "Basso")))


def _odt() -> bytes:
    style = '<style:style style:name="T1" style:family="text"><style:text-properties text:display="none"/></style:style>'
    master = ('<style:master-page style:name="Standard"><style:header><text:p>Alto</text:p></style:header>'
              "<style:header-left><text:p>Alto</text:p></style:header-left>"
              "<style:footer><text:p>Basso</text:p></style:footer></style:master-page>")
    return fx.odf("text", '<office:text><text:p>Visibile <text:span text:style-name="T1">segreto</text:span></text:p></office:text>',
                  style, master)


def _slide(name: str, text: str, attributes: str = "") -> str:
    return (f'<draw:page draw:name="{name}"{attributes}><draw:frame><draw:text-box><text:p>{text}</text:p></draw:text-box>'
            "</draw:frame></draw:page>")


def _odp() -> bytes:
    style = ('<style:style style:name="dp1" style:family="drawing-page"><style:drawing-page-properties '
             'presentation:visibility="hidden"/></style:style>')
    return fx.odf("presentation", "<office:presentation>" + _slide("a", "Segreta", ' draw:style-name="dp1"') +
                  _slide("b", "Visibile") + "</office:presentation>", style)


def _cell(text: str) -> str:
    return f'<table:table-cell office:value-type="string"><text:p>{text}</text:p></table:table-cell>'


def _ods() -> bytes:
    return fx.odf("spreadsheet", '<office:spreadsheet><table:table table:name="Spese"><table:table-column/>'
                                 '<table:table-column table:visibility="collapse"/>'
                                 f'<table:table-row>{_cell("Visibile")}{_cell("colonna")}</table:table-row>'
                                 f'<table:table-row table:visibility="collapse">{_cell("riga")}</table:table-row>'
                                 "</table:table></office:spreadsheet>")


def _text(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _xlsx() -> bytes:
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    return fx.xlsx(first=(f'<worksheet xmlns="{main}"><cols><col min="2" max="2" hidden="1"/></cols><sheetData>'
                          f'<row r="1">{_text("A1", "Visibile")}{_text("B1", "colonna")}</row>'
                          f'<row r="2" hidden="1">{_text("A2", "riga")}</row></sheetData></worksheet>'))


RTF = rb"{\rtf1\ansi{\header Alto\par}{\footer Basso\par}{\headerl Alto\par}Visibile {\v segreto}\par}"
HTML = b'<html><body><p>Visibile <span style="display:none">segreto</span></p></body></html>'

# kind, file, what it reads as, the note that says something is hidden, and which unit of the reading that is
RULE = [
    ("docx", "a.docx", _docx(), "[word/document.xml]\nVisibile [hidden: segreto]\n\n[Header]\nAlto\n\n[Footer]\nBasso", HIDDEN_NOTE, None),
    ("odt", "a.odt", _odt(), "Visibile [hidden: segreto]\n\n[Header]\nAlto\n\n[Footer]\nBasso", HIDDEN_NOTE, None),
    ("rtf", "a.rtf", RTF, "Visibile [hidden: segreto]\n\n[Header]\nAlto\n\n[Footer]\nBasso", HIDDEN_NOTE, None),
    ("html", "a.html", HTML, "Visibile [hidden: segreto]", HIDDEN_NOTE, None),
    ("xlsx", "a.xlsx", _xlsx(), "Sheet: Spese\nVisibile;[hidden: colonna]\n[hidden: riga]",
     "Hidden rows or columns present in sheet Spese: kept and marked as hidden", 0),
    ("ods", "a.ods", _ods(), "Sheet: Spese\nVisibile;[hidden: colonna]\n[hidden: riga]",
     "Hidden rows or columns present in sheet Spese: kept and marked as hidden", 0),
    ("pptx", "a.pptx", fx.pptx(hidden=(2,), footer="Basso"),
     "Slide 1 (hidden)\nFatti di causa\nNotifica del 3 marzo\n[Footer]\nBasso\nSpeaker notes: Ricordare la prescrizione",
     "Hidden slides present: 1", 0),
    ("odp", "a.odp", _odp(), "Slide 1 (hidden)\nSegreta", "Hidden slides present: 1", 0),
]
ROWS = pytest.mark.parametrize(("kind", "name", "data", "text", "note", "unit"), RULE, ids=[row[0] for row in RULE])


def shown(out: formats.Read, unit: int | None) -> str:
    return out.text if unit is None else out.units[unit]


@ROWS
def test_every_format_keeps_what_the_file_hides_between_the_hidden_marks_and_says_so(kind, name, data, text, note, unit):
    out = formats.read(kind, name, data)
    assert shown(out, unit) == text
    assert note in out.notes
    assert out.complete


@ROWS
def test_the_words_of_the_rule_are_the_callers(kind, name, data, text, note, unit):
    said = shown(formats.read(kind, name, data, locale=ITALIAN), unit)
    assert "nascosto" in said or "nascosta" in said
    assert "hidden" not in said and "Header" not in said and "Footer" not in said


def test_a_header_that_every_kind_of_page_repeats_is_written_once():
    out = formats.read("rtf", "a.rtf", RTF)
    assert out.text.count("Alto") == 1 and out.text.count("[Header]") == 1


def test_the_marks_are_written_by_one_helper_and_every_line_of_a_hidden_text_carries_them():
    assert marks.hidden("a\n b \n", ENGLISH) == "[hidden: a]\n [hidden: b] \n"
    assert marks.hidden("  ", ENGLISH) == "  "  # a line of spaces is not hidden text
    assert marks.heading(ITALIAN, "footer") == "[Piè di pagina]"
    assert marks.hidden_bounds(ITALIAN) == ("[nascosto: ", "]")
    veiled = Locale({**ENGLISH.messages, "hidden": "veiled"})  # a caller's own word reaches every format
    assert markup.html_text("<p hidden>x</p>", veiled) == "[veiled: x]"
    assert rtf.text(rb"{\rtf1 {\v x}}", veiled)[0] == "[veiled: x]"


def test_html_hides_what_its_elements_say_it_hides_wherever_they_nest():
    page = ('<div hidden><p>uno</p><div><p>due</p></div></div><p>tre<span style="color:red; DISPLAY : NONE">quattro</span>'
            "<p>cinque</p><ul><li>sei<li hidden>sette</ul>")
    assert markup.html_text(page, ENGLISH) == (
        "[hidden: uno]\n\n[hidden: due]\n\ntre[hidden: quattro]\ncinque\n\n- sei\n- [hidden: sette]")
    assert markup.html_read("<p>a</p>", ENGLISH).hidden is False and markup.html_read(page, ENGLISH).hidden


def test_a_hidden_style_of_word_hides_the_runs_that_use_it_unless_a_run_says_otherwise():
    styles = ('<w:style w:type="character" w:styleId="Nascosto"><w:rPr><w:vanish/></w:rPr></w:style>'
              '<w:style w:type="character" w:styleId="Figlio"><w:basedOn w:val="Nascosto"/></w:style>')
    runs = ('<w:p><w:r><w:rPr><w:rStyle w:val="Nascosto"/></w:rPr><w:t>uno</w:t></w:r>'
            '<w:r><w:rPr><w:rStyle w:val="Figlio"/></w:rPr><w:t xml:space="preserve"> due</w:t></w:r>'
            '<w:r><w:rPr><w:rStyle w:val="Nascosto"/><w:vanish w:val="0"/></w:rPr><w:t xml:space="preserve"> tre</w:t></w:r></w:p>')
    out = formats.read("docx", "a.docx", fx.docx(runs, styles=styles))
    assert out.text == "[word/document.xml]\n[hidden: uno due] tre"


# ---- what is not text (rfc/107) --------------------------------------------------------------------------------------

LINE = "<w:p><w:r><w:t>a</w:t></w:r></w:p>"
PROLOG = '<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0">'
SHEET = PROLOG + "<office:body><office:spreadsheet/></office:body></office:document-content>"
OMITTED = [
    ("docx", fx.docx(LINE, ("word/media/logo.png", fx.PNG)), ("image",), True),
    ("docx", fx.docx(LINE, ("word/media/logo.png", fx.PNG), ("word/charts/chart1.xml", "<c/>"), ("word/media/clip.mp4", b"00")),
     ("chart", "image", "media"), True),
    ("docx", fx.docx(LINE, ("word/embeddings/oleObject1.bin", b"00")), (), False),
    ("xlsx", fx.repack(fx.xlsx(), {"xl/media/image1.png": fx.PNG, "xl/charts/chart1.xml": "<c/>"}), ("chart", "image"), True),
    ("xlsx", fx.repack(fx.xlsx(), {"xl/embeddings/oleObject1.bin": b"00"}), (), False),
    ("pptx", fx.repack(fx.pptx(), {"ppt/media/image1.png": fx.PNG}), ("image",), True),
    ("pptx", fx.repack(fx.pptx(), {"ppt/embeddings/oleObject1.bin": b"00"}), (), False),
    ("odt", fx.repack(fx.odt(), {"Pictures/1.png": fx.PNG}), ("image",), True),
    ("odt", fx.repack(fx.odt(), {"Object 1/content.xml": SHEET}), (), False),
    ("rtf", rb"{\rtf1 a{\pict\pngblip 89504e47}b}", ("image",), True),
    ("rtf", rb"{\rtf1 a{\object{\*\objdata 0102}}b}", (), False),
]


@pytest.mark.parametrize(("kind", "data", "omitted", "complete"), OMITTED,
                         ids=["docx-logo", "docx-image-chart-media", "docx-object", "xlsx-image-chart", "xlsx-object",
                              "pptx-image", "pptx-object", "odt-image", "odt-object", "rtf-picture", "rtf-object"])
def test_a_picture_is_omitted_and_never_an_incomplete_reading_but_an_embedded_object_is(kind, data, omitted, complete):
    out = formats.read(kind, "a." + kind, data)
    assert out.omitted == omitted and out.complete is complete
    assert any("not transcribed" in note for note in out.notes)  # either way the reader is told


def test_a_page_with_a_picture_omits_it_and_a_page_without_one_omits_nothing():
    assert formats.read("html", "a.html", b'<p>a</p><img src="x.png">').omitted == ("image",)
    assert formats.read("html", "a.html", b"<p>a</p>").omitted == ()
    assert formats.read("html", "a.html", b'<p>a</p><img src="x.png">').complete


# What the round trips through LibreOffice found (rfc/111): each divergence, held without the program.

def test_a_sheet_prints_its_header_and_footer_once_each_with_the_codes_taken_out():
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    header = '&amp;L&amp;"Arial,Bold"&amp;12Studio&amp;CPagina &amp;P&amp;R&amp;D'
    sheet = (f'<worksheet xmlns="{main}"><sheetData><row r="1">{_text("A1", "Visibile")}</row></sheetData><headerFooter>'
             f"<oddHeader>{header}</oddHeader><evenHeader>{header}</evenHeader>"
             "<oddFooter>&amp;CFine &amp;&amp; chiusura</oddFooter></headerFooter></worksheet>")
    out = formats.read("xlsx", "a.xlsx", fx.xlsx(first=sheet))
    assert out.units[0] == "Sheet: Spese\nVisibile\n\n[Header]\nStudio Pagina\n\n[Footer]\nFine & chiusura"
    said = formats.read("xlsx", "a.xlsx", fx.xlsx(first=sheet), locale=ITALIAN).units[0]
    assert said.endswith("[Intestazione]\nStudio Pagina\n\n[Piè di pagina]\nFine & chiusura")


def test_an_ods_sheet_prints_the_header_and_footer_of_its_own_page_style_and_no_other():
    pages = ('<style:master-page style:name="Pagina"><style:header><text:p>Alto</text:p></style:header><style:footer>'
             '<style:region-left><text:p>Basso</text:p></style:region-left></style:footer></style:master-page>'
             '<style:master-page style:name="Default"><style:header><text:p>Predefinita</text:p></style:header></style:master-page>'
             '<style:master-page style:name="Report"><style:header><text:p>Mai</text:p></style:header></style:master-page>')
    style = '<style:style style:name="ta1" style:family="table" style:master-page-name="Pagina"/>'
    body = ('<office:spreadsheet><table:table table:name="Uno" table:style-name="ta1"><table:table-row>'
            f'{_cell("Visibile")}</table:table-row></table:table><table:table table:name="Due"><table:table-row>'
            f'{_cell("Altro")}</table:table-row></table:table></office:spreadsheet>')
    out = formats.read("ods", "a.ods", fx.odf("spreadsheet", body, style, pages))
    assert out.units == ["Sheet: Uno\nVisibile\n\n[Header]\nAlto\n\n[Footer]\nBasso", "Sheet: Due\nAltro\n\n[Header]\nPredefinita"]


@pytest.mark.parametrize("note", [rb"{\*\footnote\pard\plain {\tab Testo della nota.}}", rb"{\footnote\pard Testo della nota.}"],
                         ids=["starred", "plain"])
def test_an_rtf_footnote_stays_where_it_is_anchored(note):
    out = rtf.text(rb"{\rtf1 Corpo{\super \chftn" + note + rb"} chiuso.\par}", ENGLISH)
    assert out[0] == "Corpo [note: Testo della nota.] chiuso." and out[2]
    said = rtf.text(rb"{\rtf1 Corpo" + note + rb" chiuso.\par}", ITALIAN)[0]
    assert said == "Corpo [nota: Testo della nota.] chiuso."
    assert rtf.text(rb"{\rtf1 {\*\generator x{\footnote\pard nascosta}}Corpo\par}", ENGLISH)[0] == "Corpo"  # never from a skipped group


def test_the_lines_word_draws_above_its_notes_are_not_notes_and_a_control_character_is_not_text():
    notes = (f'<w:footnotes {W}><w:footnote w:id="0" w:type="separator"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
             '<w:footnote w:id="1" w:type="continuationSeparator"><w:p><w:r><w:continuationSeparator/></w:r></w:p></w:footnote>'
             '<w:footnote w:id="2"><w:p><w:r><w:t>Testo della nota.</w:t></w:r></w:p></w:footnote></w:footnotes>')
    out = formats.read("docx", "a.docx", fx.docx(LINE, ("word/footnotes.xml", notes)))
    assert out.text.endswith("[word/footnotes.xml]\n[Note or comment 2]\nTesto della nota.") and "comment 0" not in out.text
    assert markup.html_text("<p>a\x01b&#2;c\td</p>", ENGLISH) == "abc d"
