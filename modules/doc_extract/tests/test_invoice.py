"""The electronic invoice told as the invoice it is (rfc/103): the amounts in the currency it declares, what the
specification adds to the total (a discount, a surcharge, the stamp duty, a rounding) and the delivery notes it refers
to written out, and a closing check that says when its amounts do not add up to its declared total."""

from doc_extract import ENGLISH, ITALIAN, Locale, formats
from doc_extract import samples as fx


def invoice(*changes: tuple[str, str]) -> bytes:
    """The sample invoice with each `old` replaced by `new`; an `old` it does not hold is a mistake of the test."""
    xml = fx.FATTURA
    for old, new in changes:
        assert old in xml, old
        xml = xml.replace(old, new)
    return xml.encode()


def read(data: bytes, locale: Locale = ITALIAN) -> formats.Read:
    name = "IT01234567890_00001.xml"
    return formats.read(formats.sniff(name, data) or "xml", name, data, locale=locale)


# A surcharge on the document, a discount on the line, the stamp duty, a rounding and a delivery note: the amounts
# add up (1.205,00 + 265,10 + 0,20 + 2,00 = 1.472,30) to the total the invoice declares.
FULL = invoice(
    ("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>",
     ("<DatiBollo><BolloVirtuale>SI</BolloVirtuale><ImportoBollo>2.00</ImportoBollo></DatiBollo>"
      "<ScontoMaggiorazione><Tipo>MG</Tipo><Importo>5.00</Importo></ScontoMaggiorazione>"
      "<ImportoTotaleDocumento>1472.30</ImportoTotaleDocumento><Arrotondamento>0.20</Arrotondamento>")),
    ("</DatiGeneraliDocumento></DatiGenerali>",
     ("</DatiGeneraliDocumento><DatiDDT><NumeroDDT>88</NumeroDDT><DataDDT>2024-03-01</DataDDT>"
      "<RiferimentoNumeroLinea>1</RiferimentoNumeroLinea><RiferimentoNumeroLinea>2</RiferimentoNumeroLinea></DatiDDT>"
      "</DatiGenerali>")),
    ("<PrezzoUnitario>1200.00000000</PrezzoUnitario>",
     ("<PrezzoUnitario>1500.00000000</PrezzoUnitario><ScontoMaggiorazione><Tipo>SC</Tipo><Percentuale>20.00</Percentuale>"
      "</ScontoMaggiorazione>")),
    ("<ImponibileImporto>1200.00</ImponibileImporto><Imposta>264.00</Imposta>",
     "<ImponibileImporto>1205.00</ImponibileImporto><Imposta>265.10</Imposta>"))


def test_the_amounts_are_in_the_currency_the_invoice_declares():
    out = read(invoice(("<Divisa>EUR</Divisa>", "<Divisa>USD</Divisa>")))
    assert "divisa USD" in out.text and "€" not in out.text
    assert "Importo totale documento: 1.464,00 USD" in out.text
    assert "1. Onorario — 1 × 1.200,00 USD = 1.200,00 USD (IVA 22%)" in out.text
    assert "- aliquota 22%: imponibile 1.200,00 USD, imposta 264,00 USD" in out.text
    assert out.notes == []  # 1.200 + 264 is the 1.464 it declares


def test_an_invoice_in_euro_reads_as_before_and_one_without_a_currency_is_in_euro():
    plain = read(fx.FATTURA.encode())
    assert "1.464,00 €" in plain.text and plain.notes == []
    assert read(invoice(("<Divisa>EUR</Divisa>", ""))).text == plain.text


def test_discounts_surcharges_the_stamp_the_rounding_and_the_delivery_notes_are_written_out():
    out = read(FULL)
    assert out.text.splitlines()[3:13] == [
        "Documento TD06 (parcella) n. 12/A del 05/03/2024, divisa EUR",
        "Importo totale documento: 1.472,30 €",
        "Causale: Assistenza causa RG 123/2023",
        "Maggiorazione 5,00 €",
        "Bollo: 2,00 €",
        "Arrotondamento: 0,20 €",
        "DDT 88 (01/03/2024), linee 1, 2",
        "Linee:",
        "1. Onorario — 1 × 1.500,00 € (Sconto 20%) = 1.200,00 € (IVA 22%)",
        "Riepilogo IVA:"]
    assert out.notes == []  # the amounts add up to the total it declares, the stamp duty counted


def test_the_words_the_specification_adds_are_the_callers():
    lines = read(FULL, ENGLISH).text.splitlines()
    assert "Surcharge 5,00 €" in lines and "Stamp duty: 2,00 €" in lines and "Rounding: 0,20 €" in lines
    assert "Delivery note 88 (01/03/2024), lines 1, 2" in lines
    assert any("(Discount 20%)" in line for line in lines)


def test_a_rounding_in_the_summary_is_written_and_counted():
    out = read(invoice(("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>", "<ImportoTotaleDocumento>1464.40</ImportoTotaleDocumento>"),
                       ("<Imposta>264.00</Imposta>", "<Imposta>264.00</Imposta><Arrotondamento>0.40</Arrotondamento>")))
    assert "- aliquota 22%: imponibile 1.200,00 €, imposta 264,00 €, arrotondamento 0,40 €" in out.text
    assert out.notes == []


def test_amounts_that_do_not_add_up_to_the_declared_total_are_a_note_and_the_text_stays():
    out = read(invoice(("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>", "<ImportoTotaleDocumento>1500.00</ImportoTotaleDocumento>")))
    assert out.notes == ["Gli importi della fattura sommano 1.464,00 €, il totale dichiarato è 1.500,00 €: verificare l'originale"]
    assert "Importo totale documento: 1.500,00 €" in out.text  # what the invoice says is not corrected
    assert out.complete and out.parts == [("parcella.pdf", "application/pdf", fx.PDF)]
    assert read(invoice(("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>", "<ImportoTotaleDocumento>1500.00</ImportoTotaleDocumento>")),
                ENGLISH).notes == ["The amounts of the invoice add up to 1.464,00 €, the declared total is 1.500,00 €: check the original"]


def test_a_cent_of_difference_is_a_rounding_and_an_invoice_without_a_total_or_a_summary_has_nothing_to_check():
    assert read(invoice(("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>", "<ImportoTotaleDocumento>1464.01</ImportoTotaleDocumento>"))).notes == []
    assert read(invoice(("<ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento>", ""))).notes == []
    summary = ("<DatiRiepilogo><AliquotaIVA>22.00</AliquotaIVA><ImponibileImporto>1200.00</ImponibileImporto>"
               "<Imposta>264.00</Imposta></DatiRiepilogo>")
    assert read(invoice((summary, ""))).notes == []
