"""What a reader gives is what the file says, in the dialects the files come in: Strict Open XML (rfc/102), a formula
no program stored the result of and a fraction format (rfc/104), a diagram, a check box and a file the tokenizer
could not read to its end (rfc/106), a mail's date at the offset it was sent at (rfc/108)."""

import datetime

import pytest

from doc_extract import ENGLISH, ITALIAN, Locale, formats
from doc_extract import samples as fx

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
LINE = "<w:p><w:r><w:t>Testo</w:t></w:r></w:p>"


def read(name: str, data: bytes, locale: Locale = ENGLISH) -> formats.Read:
    kind = formats.sniff(name, data)
    assert kind is not None, f"{name} was not recognised"
    return formats.read(kind, name, data, locale=locale)


def facts(out: formats.Read) -> tuple:
    return out.text, out.units, out.notes, out.complete, out.omitted


# ---- Strict Open XML (rfc/102) ---------------------------------------------------------------------------------------

TABLE = "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>a</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>b</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
STRICT = [("a.docx", fx.docx(f'{LINE}<w:p><w:r><w:t>nota</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r></w:p>{TABLE}')),
          ("a.xlsx", fx.xlsx()), ("a.pptx", fx.pptx())]


@pytest.mark.parametrize(("name", "data"), STRICT, ids=[name[2:] for name, _ in STRICT])
def test_a_file_saved_as_strict_open_xml_reads_as_the_transitional_one_does(name, data):
    twin = fx.strict(data)
    assert twin != data
    assert formats.sniff(name, twin) == formats.sniff(name, data)
    before, after = read(name, data), read(name, twin)
    assert after.text and facts(after) == facts(before)


def test_the_strict_samples_hold_no_transitional_name_of_the_three_vocabularies():
    import io
    import zipfile

    for _, data in STRICT:
        with zipfile.ZipFile(io.BytesIO(fx.strict(data))) as archive:
            xml = "".join(archive.read(n).decode() for n in archive.namelist() if n.endswith((".xml", ".rels")))
        assert "purl.oclc.org/ooxml/" in xml
        assert not any(f"openxmlformats.org/{kind}/2006/main" in xml for kind in ("wordprocessingml", "spreadsheetml", "presentationml"))


def test_a_body_that_reads_as_nothing_while_its_xml_has_text_is_not_a_complete_reading():
    alien = '<d:document xmlns:d="urn:other"><d:body><d:p><d:r><d:t>Testo</d:t></d:r></d:p></d:body></d:document>'
    docx = read("a.docx", fx.build_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": alien}))
    assert not docx.complete and ENGLISH.say("text_unread") in docx.notes
    sheet = ('<worksheet xmlns="urn:other"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Testo</t></is></c></row>'
             "</sheetData></worksheet>")
    xlsx = read("a.xlsx", fx.xlsx(first=sheet))
    assert not xlsx.complete and ENGLISH.say("text_unread") in xlsx.notes
    slide = ('<p:sld xmlns:p="urn:other"><p:cSld><p:spTree><p:sp><p:txBody><p:p><p:r><p:t>Testo</p:t></p:r></p:p></p:txBody></p:sp>'
             "</p:spTree></p:cSld></p:sld>")
    pptx = read("a.pptx", fx.repack(fx.pptx(), {"ppt/slides/slide1.xml": slide}))
    assert not pptx.complete and ENGLISH.say("text_unread") in pptx.notes
    assert read("a.docx", fx.docx(LINE)).complete and read("a.xlsx", fx.xlsx()).complete  # a file it understands is


def test_a_body_with_only_empty_paragraphs_is_empty_and_complete():
    out = read("a.docx", fx.docx("<w:p/><w:p><w:r><w:t> </w:t></w:r></w:p>"))
    assert out.complete and ENGLISH.say("text_unread") not in out.notes


# ---- formulas and fractions (rfc/104) ----------------------------------------------------------------------------------

def test_a_formula_with_no_stored_result_is_written_as_it_is_and_never_computed():
    sheet = (f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"><c r="A1"><v>10</v></c><c r="B1"><v>5</v></c>'
             '<c r="C1"><f>SUM(A1:B1)</f></c></row><row r="2"><c r="A2"><f>A1*2</f><v>20</v></c>'
             '<c r="B2"><f>IF(A1&gt;5,"si","no")</f></c></row></sheetData></worksheet>')
    out = read("a.xlsx", fx.xlsx(first=sheet))
    assert out.units[0] == 'Sheet: Spese\n10;5;=SUM(A1:B1)\n20;=IF(A1>5,"si","no")'  # the stored result of A2 is what it shows
    assert out.notes == ["Sheet Spese: formulas without a stored result are shown as written, not computed", "Hidden sheets present: Bozza"]
    assert out.complete
    assert read("a.xlsx", fx.xlsx(first=sheet), ITALIAN).notes[0] == (
        "Foglio Spese: le formule senza risultato memorizzato sono riportate come scritte, non calcolate")
    assert read("a.xlsx", fx.xlsx()).notes == ["Hidden sheets present: Bozza"]  # no formula without a result: no note


def test_a_formula_whose_stored_result_is_an_empty_text_is_that_text():
    sheet = (f'<worksheet xmlns="{MAIN}"><sheetData><row r="1"><c r="A1" t="str"><f>""</f><v></v></c>'
             '<c r="B1" t="inlineStr"><is><t>x</t></is></c></row></sheetData></worksheet>')
    out = read("a.xlsx", fx.xlsx(first=sheet))
    assert out.units[0] == "Sheet: Spese\n;x" and ENGLISH.say("formula_unstored", name="Spese") not in out.notes


FRACTIONS = (f'<styleSheet xmlns="{MAIN}"><numFmts count="2"><numFmt numFmtId="164" formatCode="# ?/8"/>'
             '<numFmt numFmtId="165" formatCode="?/?"/></numFmts><cellXfs count="4"><xf numFmtId="12"/><xf numFmtId="13"/>'
             '<xf numFmtId="164"/><xf numFmtId="165"/></cellXfs></styleSheet>')


def numbers(*rows: list[tuple[int, float]]) -> str:
    """A sheet of rows of (style, value) cells."""
    cells = ["".join(f'<c r="{chr(65 + k)}{n}" s="{style}"><v>{value}</v></c>' for k, (style, value) in enumerate(row))
             for n, row in enumerate(rows, 1)]
    return f'<worksheet xmlns="{MAIN}"><sheetData>' + "".join(f'<row r="{n}">{c}</row>' for n, c in enumerate(cells, 1)) + "</sheetData></worksheet>"


def test_a_fraction_format_shows_a_fraction_and_not_the_decimal_number():
    sheet = numbers([(0, 3.25), (0, 0.5), (0, 2), (0, -1.5)],          # builtin 12, "# ?/?"
                    [(1, 0.75), (1, 2.0625)],                           # builtin 13, "# ??/??"
                    [(2, 1.25), (2, 0.5)],                              # "# ?/8": the denominator is always 8
                    [(3, 2.5), (3, 0.75)],                              # "?/?": one improper fraction
                    [(0, 3.14159), (3, 0.14)])                          # the closest one up to the format's digits
    out = read("a.xlsx", fx.repack(fx.xlsx(first=sheet), {"xl/styles.xml": FRACTIONS}))
    assert out.units[0] == "Sheet: Spese\n3 1/4;1/2;2;-1 1/2\n3/4;2 1/16\n1 2/8;4/8\n5/2;3/4\n3 1/7;1/7"


# ---- a diagram, a check box, a tokenizer that stopped (rfc/106) ---------------------------------------------------------

DGM = ('xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')


def point(ident: str, text: str = "", kind: str = "") -> str:
    body = f"<dgm:t><a:p><a:r><a:t>{text}</a:t></a:r></a:p></dgm:t>" if text else ""
    attribute = f' type="{kind}"' if kind else ""
    return f'<dgm:pt modelId="{ident}"{attribute}>{body}</dgm:pt>'


# A tree: "Atto" over "Citazione" (first) and "Notifica" (second), the points listed in another order; a layout point
# (type pres) that holds a word of the layout, never the diagram's.
DIAGRAM = (f"<dgm:dataModel {DGM}><dgm:ptLst>{point('1', kind='doc')}{point('2', 'Atto')}{point('4', 'Notifica')}"
           f"{point('3', 'Citazione')}{point('5', 'layout', 'pres')}</dgm:ptLst><dgm:cxnLst>"
           '<dgm:cxn modelId="10" srcId="1" destId="2" srcOrd="0"/><dgm:cxn modelId="11" srcId="2" destId="4" srcOrd="1"/>'
           '<dgm:cxn modelId="12" srcId="2" destId="3" srcOrd="0"/></dgm:cxnLst></dgm:dataModel>')


def test_the_text_of_a_diagram_in_a_word_file_is_read_in_the_order_the_diagram_reads():
    out = read("a.docx", fx.docx(LINE, ("word/diagrams/data1.xml", DIAGRAM)))
    assert out.text == "[word/document.xml]\nTesto\n\n[Diagram]\nAtto\nCitazione\nNotifica"
    assert read("a.docx", fx.docx(LINE, ("word/diagrams/data1.xml", DIAGRAM)), ITALIAN).text.endswith("[Diagramma]\nAtto\nCitazione\nNotifica")
    assert out.complete


def test_the_text_of_a_diagram_on_a_slide_follows_the_slide():
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData" '
            'Target="../diagrams/data1.xml"/></Relationships>')
    out = read("a.pptx", fx.repack(fx.pptx(), {"ppt/slides/_rels/slide1.xml.rels": rels, "ppt/diagrams/data1.xml": DIAGRAM}))
    assert out.units[1] == "Slide 2\nConclusioni\nSi chiede il rigetto\n[Diagram]\nAtto\nCitazione\nNotifica"
    assert out.units[0] == read("a.pptx", fx.pptx()).units[0]  # the other slide has no diagram


def box(state: str) -> str:
    return ('<w:sdt><w:sdtPr><w14:checkbox xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml">'
            f"{state}</w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:t>x</w:t></w:r></w:sdtContent></w:sdt>")


def field(*state: str) -> str:
    return ('<w:r><w:fldChar w:fldCharType="begin"><w:ffData><w:checkBox>' + "".join(state) + "</w:checkBox></w:ffData></w:fldChar></w:r>")


def test_a_check_box_is_read_as_its_state():
    checked = '<w14:checked xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" w14:val="1"/>'
    unchecked = checked.replace('w14:val="1"', 'w14:val="0"')
    body = "".join(f"<w:p><w:r><w:t>{label} </w:t></w:r>{control}</w:p>" for label, control in [
        ("uno", box(checked)), ("due", box(unchecked)), ("tre", box("")),
        ("quattro", field('<w:default w:val="0"/>', "<w:checked/>")), ("cinque", field('<w:default w:val="1"/>')),
        ("sei", field('<w:default w:val="0"/>')), ("sette", field('<w:default w:val="1"/>', '<w:checked w:val="0"/>'))])
    assert read("a.docx", fx.docx(body)).text == (
        "[word/document.xml]\nuno ☒\ndue ☐\ntre ☐\nquattro ☒\ncinque ☒\nsei ☐\nsette ☐")


def test_an_rtf_that_the_tokenizer_did_not_read_to_the_end_says_so():
    out = read("a.rtf", rb"{\rtf1 testo}" + b"\\")  # a backslash that begins nothing
    assert out.text == "testo" and out.notes == ["RTF not read to its end: the rest is missing"] and not out.complete
    assert read("a.rtf", rb"{\rtf1 testo}").complete
    over = read("a.rtf", rb"{\rtf1 a\bin999 b}")  # a binary run longer than the file
    assert not over.complete and ENGLISH.say("rtf_stopped") in over.notes


def test_a_control_word_of_any_length_is_a_control_word_and_never_text():
    long = b"{\\rtf1 a\\" + b"x" * 40 + b"1 b}"  # more letters than the 32 the format allows a word
    out = read("a.rtf", long)
    assert out.text == "ab" and out.complete


# ---- the date of a mail (rfc/108) ---------------------------------------------------------------------------------------

LATE = fx.eml().replace(b"10:30:00 +0100", b"00:30:00 +0100")


def date_line(out: formats.Read) -> str:
    return next(line for line in out.text.splitlines() if line.split(":")[0] in ("Date", "Data"))


def test_a_mail_date_keeps_the_offset_it_was_sent_at_so_the_day_does_not_move():
    assert date_line(read("m.eml", LATE)) == "Date: 2024-03-05 00:30 (+01:00)"  # in UTC it would be the 4th
    assert date_line(read("m.eml", LATE, ITALIAN)) == "Data: 05/03/2024 00:30 (+01:00)"
    west = fx.eml().replace(b"10:30:00 +0100", b"22:30:00 -0800")
    assert date_line(read("m.eml", west)) == "Date: 2024-03-05 22:30 (-08:00)"
    assert date_line(read("m.eml", fx.eml().replace(b"+0100", b"+0000"))) == "Date: 2024-03-05 10:30 (UTC)"
    assert date_line(read("m.eml", fx.eml().replace(b"+0100", b"-0000"))) == "Date: 2024-03-05 10:30"  # no zone is told


def test_the_zone_a_date_is_shown_in_is_the_callers_choice():
    minus5 = Locale(ENGLISH.messages, zone=datetime.timezone(datetime.timedelta(hours=-5)))
    assert date_line(read("m.eml", LATE, minus5)) == "Date: 2024-03-04 18:30 (-05:00)"
    assert date_line(read("m.eml", LATE, Locale(ENGLISH.messages, zone=datetime.UTC))) == "Date: 2024-03-04 23:30 (UTC)"
    assert date_line(read("m.eml", fx.eml().replace(b"+0100", b"-0000"), minus5)) == "Date: 2024-03-05 10:30"  # nothing to convert
    assert date_line(read("m.msg", fx.msg(), Locale(ENGLISH.messages, zone=datetime.timezone(datetime.timedelta(hours=1))))) == (
        "Date: 2024-03-05 10:30 (+01:00)")
    assert date_line(read("m.msg", fx.msg())) == "Date: 2024-03-05 09:30 (UTC)"
