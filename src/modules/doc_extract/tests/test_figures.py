"""A figure, a date, an article number is read as the file shows it, to the character: a footnote mark set apart from
the figure before it, the number Word writes before a clause, a moved passage once, a rounded amount as the
spreadsheet rounds it. One character off is a different amount, a different date or a different article."""

import pytest

from doc_extract import ITALIAN, OcrPage, docx, formats, identifiers
from doc_extract import samples as fx


def _p(text: str, props: str = "", run: str = "") -> str:
    return f"<w:p><w:pPr>{props}</w:pPr><w:r><w:rPr>{run}</w:rPr><w:t xml:space=\"preserve\">{text}</w:t></w:r></w:p>"


def _lvl(at: int, kind: str, text: str, *, start: int = 1, extra: str = "") -> str:
    return (f'<w:lvl w:ilvl="{at}"><w:start w:val="{start}"/><w:numFmt w:val="{kind}"/><w:lvlText w:val="{text}"/>'
            f'{extra}</w:lvl>')


def _num(ident: int, abstract: int, overrides: str = "") -> str:
    return f'<w:num w:numId="{ident}"><w:abstractNumId w:val="{abstract}"/>{overrides}</w:num>'


def _listed(ident: int, at: int = 0) -> str:
    return f'<w:numPr><w:ilvl w:val="{at}"/><w:numId w:val="{ident}"/></w:numPr>'


def _body(data: bytes) -> list[str]:
    return docx.read(data, locale=ITALIAN).text.split("\n")[1:]


def test_the_number_word_writes_before_an_article_and_its_clauses_is_read_with_them():
    numbering = ('<w:abstractNum w:abstractNumId="1">'
                 + _lvl(0, "decimal", "Art. %1 -", extra='<w:pStyle w:val="Articolo"/><w:suff w:val="space"/>')
                 + _lvl(1, "lowerLetter", "%2)") + _lvl(2, "lowerRoman", "%1.%2.%3", extra="<w:isLgl/>")
                 + '</w:abstractNum><w:abstractNum w:abstractNumId="2">' + _lvl(0, "upperRoman", "%1.")
                 + "</w:abstractNum>" + _num(1, 1) + _num(2, 2) + _num(3, 2, '<w:lvlOverride w:ilvl="0">'
                                                                          '<w:startOverride w:val="7"/></w:lvlOverride>'))
    styles = ('<w:style w:type="paragraph" w:styleId="Articolo"><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr>'
              '</w:pPr></w:style><w:style w:type="paragraph" w:styleId="Articolo2"><w:basedOn w:val="Articolo"/>'
              "</w:style>")
    article = '<w:pStyle w:val="Articolo"/>'
    body = (_p("Oggetto", article) + _p("il contratto", _listed(1, 1)) + _p("la proroga", _listed(1, 1))
            + _p("primo comma", _listed(1, 2)) + _p("Durata", '<w:pStyle w:val="Articolo2"/>')
            + _p("nuovo punto", _listed(1, 1)) + _p("non numerato", article + _listed(0))
            + _p("Premesse", _listed(2)) + _p("", _listed(2)) + _p("Fatto", _listed(2)) + _p("Diritto", _listed(3))
            + f"<w:tbl><w:tr><w:tc>{_p('Spese', article)}</w:tc></w:tr></w:tbl>")
    data = fx.docx(body, numbering=numbering, styles=styles)
    assert _body(data) == ["Art. 1 - Oggetto", "a)\til contratto", "b)\tla proroga", "1.2.1\tprimo comma",
                           "Art. 2 - Durata", "a)\tnuovo punto", "non numerato", "I.\tPremesse", "III.\tFatto",
                           "VII.\tDiritto", "[Tabella]", "Art. 3 - Spese"]  # list 3 restarts the count at 7
    assert docx.tables(data) == [[["Art. 3 - Spese"]]]


def test_a_raised_figure_never_joins_the_figure_or_the_word_before_it():
    styles = ('<w:style w:type="character" w:styleId="Rimando"><w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
              "</w:style>")
    body = ("<w:p><w:r><w:t>euro 42.956,56</w:t></w:r><w:r><w:rPr><w:vertAlign w:val=\"superscript\"/></w:rPr>"
            "<w:t>1</w:t></w:r><w:r><w:t xml:space=\"preserve\"> per 120 m</w:t></w:r><w:r><w:rPr>"
            "<w:rStyle w:val=\"Rimando\"/></w:rPr><w:t>2</w:t></w:r><w:r><w:t xml:space=\"preserve\"> al 27/08/2022</w:t>"
            "</w:r><w:r><w:rPr><w:rStyle w:val=\"Rimando\"/><w:vertAlign w:val=\"baseline\"/></w:rPr><w:t>3</w:t></w:r>"
            "</w:p>")
    assert _body(fx.docx(body, styles=styles)) == ["euro 42.956,56¹ per 120 m² al 27/08/20223"]


def test_a_moved_passage_reads_once_where_it_went_and_a_drawing_once_from_its_first_choice():
    moved = ('<w:p><w:moveFrom w:id="1"><w:r><w:t>Il termine scade il 3 marzo.</w:t></w:r></w:moveFrom>'
             '<w:r><w:t>Le parti convengono.</w:t></w:r></w:p>'
             '<w:p><w:moveTo w:id="2"><w:r><w:t>Il termine scade il 3 marzo.</w:t></w:r></w:moveTo></w:p>')
    drawing = ("<w:p><w:r><mc:AlternateContent><mc:Choice Requires=\"wps\"><w:txbxContent>"
               + _p("Totale") + _p("1.250,00") + "</w:txbxContent></mc:Choice><mc:Fallback><w:pict><w:txbxContent>"
               + _p("Totale") + _p("1.250,00") + "</w:txbxContent></w:pict></mc:Fallback></mc:AlternateContent>"
               "</w:r></w:p>")
    hyphen = "<w:p><w:r><w:t>art. 2</w:t><w:noBreakHyphen/><w:t>bis</w:t></w:r></w:p>"
    out = docx.read(fx.docx(moved + drawing + hyphen), locale=ITALIAN)
    assert out.text.split("\n")[1:] == ["Le parti convengono.", "Il termine scade il 3 marzo.", "Totale", "1.250,00",
                                        "art. 2-bis"]
    assert ITALIAN.say("docx_revisions") in out.notes


def test_an_amount_is_rounded_as_the_spreadsheet_shows_it_never_as_its_binary_value():
    values = [(2, 0.125), (2, 2.675), (2, 1.005), (2, -2.675), (2, 1234.565), (3, 0.125), (3, 0.0725)]
    cells = "".join(f'<c r="{column}1" s="{style}"><v>{value}</v></c>' for column, (style, value) in zip("ABCDEFG", values))
    sheet = (f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">'
             f"{cells}</row></sheetData></worksheet>")
    out = formats.read("xlsx", "conti.xlsx", fx.xlsx(first=sheet), locale=ITALIAN)
    assert out.units[0].split("\n")[1].split(";") == ["0,13 €", "2,68 €", "1,01 €", "-2,68 €", "1.234,57 €", "13%", "7%"]


def test_an_identifier_misread_by_a_look_alike_is_put_back_only_where_its_shape_demands_it_and_its_check_holds():
    assert (identifiers.cf_check("RSSMRA85T10A562"), identifiers.piva_check("0123456789")) == ("S", "7")
    assert identifiers.iban_valid("IT60X0542811101000000123456") and not identifiers.iban_valid("IT61X0542811101000000123456")
    read = ("IBAN IT95 0027 6767 2372 2722 0728 580 intestato a RSSMRA85T1OA562S, P.IVA O1234567897, IBAN "
            "IT60X0542811101000000123456.")
    out = identifiers.verify(read)
    assert out.text == ("IBAN IT95 O027 6767 2372 2722 0728 580 intestato a RSSMRA85T10A562S, P.IVA 01234567897, IBAN "
                        "IT60X0542811101000000123456.")
    assert (out.fixed, out.doubtful) == (("IT95O0276767237227220728580", "RSSMRA85T10A562S", "01234567897"), ())


def test_a_lower_case_look_alike_of_a_digit_is_put_back_in_an_iban_whose_check_then_holds():
    out = identifiers.verify("| IBAN (a gruppi) | IT6o X054 28i1 1010 0000 0123 456 |")
    assert out == identifiers.Verified("| IBAN (a gruppi) | IT60 X054 2811 1010 0000 0123 456 |",
                                       ("IT60X0542811101000000123456",))


@pytest.mark.parametrize(("text", "doubtful"), [
    ("IBAN 85 B747 1056 8803 9556 9045 698 - periodo", "85B7471056880395569045698"),  # a stamp over IT and a digit
    ("Codice fiscale (2) BFCVP98H22A682H", "BFCVP98H22A682H"),  # a letter lost: no check is left to make
    ("C.F. BFCVVPP98H22A682H", "BFCVVPP98H22A682H"),  # one too many
    ("Calcolato al 130/3/2025 con", "130/3/2025"), ("| 06/07/202 | Bonifico", "06/07/202"),
    ("| 513,532,59 | 7,15 |", "513,532,59")])
def test_an_identifier_or_a_figure_no_document_writes_is_named_and_left_as_written(text, doubtful):
    assert identifiers.verify(text) == identifiers.Verified(text, (), (doubtful,))


@pytest.mark.parametrize(("text", "doubtful"), [
    ("IBAN IT60 0054 2811 1010 0000 0123 456", "IT6000542811101000000123456"),  # the CIN X read 0: O fails the check
    ("IBAN IT61X0542811101000000123456", "IT61X0542811101000000123456"),  # a check digit misread is never guessed
    ("IBAN IT95O027676723722722O728580", "IT95O027676723722722O728580"),  # an O in the account, where either fits
    ("IT60 X054 2811 1010 0000 0123 45 Banca", "IT60X054281110100000012345B"),  # a character missing
    ("codice fiscale RSSMRA85T10A562T", "RSSMRA85T10A562T"), ("codice ABCDEF12G34H567I", "ABCDEF12G34H567I"),
    ("P.IVA 01234567891", "01234567891"), ("pari a € 8.438.20 oltre", "8.438.20"),
    ("interessi ex D.Lys. n. 231/2002", "D.Lys."), ("ai sensi del D.P.F. 9 ottobre 2002, n. 445", "D.P.F."),
    ("art. 2271-his c.p.c.", "his"), ("artt. 2271-bis e 2272-tcr c.p.c.", "tcr"), ("art. 615 c.p.e.", "c.p.e.")])
def test_an_identifier_whose_check_fails_is_named_and_left_as_written(text, doubtful):
    assert identifiers.verify(text) == identifiers.Verified(text, (), (doubtful,))


@pytest.mark.parametrize("text", [
    "IT 12 SERVICES AND MORE THINGS HERE", "IT is 12 good", "protocollo 2023000123456789 ABCDEFGHIJKLMNOP",
    "Specifica 12345678901", "P. IVA: IT 01234567897", "€ 8.438,20 e 1.234.567 e 335.123.45.67 e 1.12.20",
    "ex D.Lgs. n. 231/2002, DLgs. 231/2002, D. Lgs 231/2001, D.P.R. 445/2000, D.P.G.R. 12/2020, Dir. 2019/1023",
    "Doc. 12/2020, sentenza n. 12/2020, L. 241/1990, D.L. 18/2020, decreto 9 ottobre 2002, n. 231",
    "artt. 2271-bis e 2272-ter c.p.c., art. 2 cpv. 1, art. 5 per cento, 32-bit, art. 615 c.d.s., art. 1-quinquies",
    "FR14 2004 1010 0505 0001 3M02 606 e IBAN IT60X0542811101000000123456, telaio ZFA31200000123456",
    "dal 14/03/2026 al 27.02/2025, 1.250.000 e 1,234,567, ore 10.30.45, 2024-01-15, n. 12/345/2024, 1.12.2024"])
def test_what_only_looks_like_an_identifier_is_left_alone(text):
    assert identifiers.verify(text) == identifiers.Verified(text)


def test_an_engines_page_with_a_failed_check_is_uncertain_and_one_put_right_stays_read():
    wrong = identifiers.verified(OcrPage("IBAN IT61X0542811101000000123456", "read", 91.0))
    assert (wrong.status, wrong.reason, wrong.confidence) == ("uncertain", "unverified_identifier", 91.0)
    right = identifiers.verified(OcrPage("C.F. RSSMRA85T1OA562S", "read"))
    assert (right.text, right.status) == ("C.F. RSSMRA85T10A562S", "read")
    assert identifiers.verified(OcrPage(status="failed", reason="x")) == OcrPage(status="failed", reason="x")


def test_a_raised_figure_in_rtf_is_set_apart_and_a_list_keeps_its_number():
    data = (rb"{\rtf1\ansi {\pntext 1.\tab}Euro 42.956,56{\super 1} al 27/08/2022\super 3\nosupersub , m\up6 2\up0  "
            rb"e art. 2{\super bis}.\par}")
    assert formats.read("rtf", "atto.rtf", data).text == "1.\tEuro 42.956,56¹ al 27/08/2022³, m² e art. 2bis."


def test_a_raised_figure_in_an_opendocument_text_is_set_apart():
    styles = ('<style:style style:name="T1" style:family="text"><style:text-properties style:text-position="super 58%"/>'
              '</style:style><style:style style:name="T2" style:family="text">'
              '<style:text-properties style:text-position="33% 58%"/></style:style><style:style style:name="T3" '
              'style:family="text"><style:text-properties style:text-position="-33% 58%"/></style:style>')
    body = ('<office:text><text:p>Euro 42.956,56<text:span text:style-name="T1">1</text:span> per 120 m'
            '<text:span text:style-name="T2">2</text:span>, H<text:span text:style-name="T3">2</text:span>O.</text:p>'
            "</office:text>")
    assert formats.read("odt", "atto.odt", fx.odf("text", body, styles)).text == "Euro 42.956,56¹ per 120 m², H2O."


def test_an_opendocument_list_and_heading_show_the_number_their_style_counts():
    tab = '<style:list-level-properties><style:list-level-label-alignment text:label-followed-by="{}"/>' \
          "</style:list-level-properties>"
    styles = ('<text:list-style style:name="L1"><text:list-level-style-number text:level="1" style:num-suffix="." '
              f'style:num-format="1">{tab.format("listtab")}</text:list-level-style-number>'
              '<text:list-level-style-number text:level="2" style:num-suffix=")" style:num-format="a">'
              f'{tab.format("space")}</text:list-level-style-number></text:list-style>'
              '<text:list-style style:name="L2"><text:list-level-style-bullet text:level="1" text:bullet-char="&#xF0B7;"/>'
              '</text:list-style><text:list-style style:name="L3"><text:list-level-style-number text:level="1" '
              f'style:num-suffix="." style:num-format="I">{tab.format("listtab")}</text:list-level-style-number>'
              '</text:list-style><text:outline-style style:name="Outline"><text:outline-level-style text:level="1" '
              'style:num-prefix="Art. " style:num-suffix=" -" style:num-format="1"/></text:outline-style>')

    def items(*texts: str, attrs: str = "") -> str:
        return "".join(f"<text:list-item{attrs}><text:p>{t}</text:p></text:list-item>" for t in texts)

    seventh = ' text:start-value="7"'
    body = ('<office:text><text:h text:outline-level="1">Oggetto</text:h>'
            f'<text:list text:style-name="L1"><text:list-item><text:p>il contratto</text:p><text:list>'
            f'{items("prima", "seconda")}</text:list></text:list-item>{items("le spese")}</text:list><text:p>Testo</text:p>'
            f'<text:list text:style-name="L1" text:continue-numbering="true">{items("la sede")}</text:list>'
            f'<text:list text:style-name="L3">{items("Diritto", attrs=seventh)}</text:list>'
            f'<text:list text:style-name="L2">{items("punto")}</text:list><text:h text:outline-level="1">Spese</text:h>'
            f'<text:list text:style-name="L1">{items("<text:number>9. </text:number>già numerato")}</text:list>'
            "</office:text>")
    assert formats.read("odt", "atto.odt", fx.odf("text", body, styles)).text.split("\n") == [
        "Art. 1 - Oggetto", "1.\til contratto", "a) prima", "b) seconda", "2.\tle spese", "Testo", "3.\tla sede",
        "VII.\tDiritto", "• punto", "Art. 2 - Spese", "9. già numerato"]


def test_an_e_invoice_quantity_keeps_every_decimal_it_has():
    invoice = fx.FATTURA.replace("<Quantita>1.00000000</Quantita>", "<Quantita>2.12500000</Quantita>")
    assert "1. Onorario — 2,125 × 1.200,00 €" in formats.read("xml", "f.xml", invoice.encode(), locale=ITALIAN).text
