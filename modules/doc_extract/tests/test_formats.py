"""Every format, read in Italian: what a file is is told by its content, each format gives its exact text, and every
hostile file is refused by the guard written for it. A guard test has two halves: the sample is refused with the real
limit, and read in full once that limit is raised, so the guard is what stopped it. The samples are real files built
in code (`doc_extract.samples`); LibreOffice ($SOFFICE, else the PATH) and openssl are used when present."""

import io
import os
import shutil
import subprocess
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from doc_extract import ITALIAN, LibreOffice, Limits, formats, guard, mail, signed
from doc_extract import samples as fx

MB = 1024 * 1024
FAST = 5.0  # seconds: every hostile input is judged in far less; the margin is for a loaded machine


# The real LibreOffice, when $SOFFICE names it or it is on the PATH; a started profile ($SOFFICE_PROFILE_TEMPLATE) saves
# its first-start work on every conversion.
REAL = LibreOffice(os.environ.get("SOFFICE") or None, os.environ.get("SOFFICE_PROFILE_TEMPLATE") or None)


def read_as(kind: str, name: str, data: bytes, converter: LibreOffice | None = REAL,
            limits: Limits | None = None) -> formats.Read:
    return formats.read(kind, name, data, locale=ITALIAN, converter=converter, limits=limits)


def read(name: str, data: bytes, converter: LibreOffice | None = REAL, limits: Limits | None = None) -> formats.Read:
    kind = formats.sniff(name, data, limits=limits)
    assert kind is not None, f"{name} was not recognised"
    return read_as(kind, name, data, converter, limits)


def timed(name: str, data: bytes) -> tuple[formats.Read, float]:
    start = time.perf_counter()
    out = read(name, data)
    return out, time.perf_counter() - start


def part_names(out: formats.Read) -> list[str]:
    return [name for name, _, _ in out.parts]


def refused(out: formats.Read, note: str) -> None:
    """Nothing came out of the file but the note that says why."""
    assert out.notes == [note]
    assert not out.complete
    assert not out.text
    assert not out.parts


HEIC = fx.heic_photo()


# ---- the contract --------------------------------------------------------------------------------------------------

def test_the_result_type_and_the_depth_are_the_ones_the_caller_relies_on():
    assert formats.Read is guard.Read
    assert formats.MAX_DEPTH == 4
    empty = formats.Read()
    assert (empty.text, empty.units, empty.unit, empty.notes, empty.parts, empty.complete, empty.omitted) == (
        "", None, "page", [], [], True, ())
    assert formats.Read().notes is not formats.Read().notes


def test_a_kind_nobody_knows_is_a_note_and_never_an_error():
    out = read_as("martian", "a.mrt", b"data")
    assert out.notes == ["formato non riconosciuto"]
    assert not out.complete


# ---- sniffing: the content decides, the name is a hint ------------------------------------------------------------------

SNIFFED = [
    ("atto.pdf", fx.PDF, "pdf"),
    ("atto.docx", fx.PDF, "pdf"),  # a PDF with a lying name
    ("atto.pdf", fx.build_zip({"a.txt": "x"}), "zip"),  # a ZIP with a lying name
    ("atto.pdf", fx.eml(), "eml"),
    ("atto.txt", fx.xlsx(), "xlsx"),
    ("atto.xlsx", fx.odt(), "odt"),
    ("atto.docx", fx.RTF, "rtf"),
    ("atto", fx.build_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": "<w/>"}), "docx"),
    ("atto.docx", fx.xlsx(), "xlsx"),
    ("atto.xlsx", fx.pptx(), "pptx"),
    ("a.zip", fx.ods(), "ods"),
    ("a.zip", fx.odp(), "odp"),
    ("a.zip", fx.build_zip({"[Content_Types].xml": "<Types/>", "visio/document.xml": "<v/>"}), "opc"),
    ("scan.pdf", fx.PNG, "image"),
    ("scan", b"\xff\xd8\xff\xe0" + bytes(30), "image"),
    ("scan", b"II*\x00" + bytes(30), "image"),
    ("scan", b"GIF89a" + bytes(30), "image"),
    ("IMG_0001.jpg", HEIC, "heic"),
    ("a.bin", fx.msg(), "msg"),
    ("a.msg", fx.cfb({"WordDocument": bytes(5000)}), "doc"),
    ("a.doc", fx.cfb({"Workbook": bytes(5000)}), "xls"),
    ("a.doc", fx.cfb({"PowerPoint Document": bytes(5000)}), "ppt"),
    ("a.xlsx", fx.cfb({"EncryptedPackage": bytes(5000), "EncryptionInfo": bytes(100)}), "encrypted"),
    ("a.pdf", fx.p7m(fx.PDF), "p7m"),
    ("a.pdf", fx.p7m(fx.PDF, chunked=True), "p7m"),
    ("a.pdf", fx.p7m(fx.PDF, indefinite=True), "p7m"),
    ("a.pdf", b"-----BEGIN PKCS7-----\n" + __import__("base64").encodebytes(fx.p7m(fx.PDF)) + b"-----END PKCS7-----\n", "p7m"),
    ("a.txt", fx.tsd(fx.PDF), "tsd"),
    ("a.m7m", fx.eml(), "m7m"),
    ("a.eml", fx.eml(), "eml"),
    ("a.dat", b"<?xml version='1.0'?><a/>", "xml"),
    ("a.txt", fx.FATTURA.encode(), "xml"),
    ("a.dat", fx.HTML, "html"),
    ("a.txt", b"<table><tr><td>1</td></tr></table>", "html"),
    ("a.csv", fx.CSV, "csv"),
    ("a.xls", b"Data,Importo\n1,2\n3,4\n", "csv"),
    ("a.txt", b"Data;Importo\n1;2\n3;4\n", "txt"),  # a table by content, plain text by name: the name decides what content cannot
    ("a.txt", "Perché è così\n".encode("cp1252"), "txt"),
    ("a.pdf", b"just words", "txt"),
    ("a.mp3", b"ID3" + bytes(100), "audio"),
    ("a.wav", b"RIFF" + bytes(4) + b"WAVEfmt " + bytes(100), "audio"),
    ("a.mp4", bytes(3) + b"\x18ftypisom" + bytes(50), "video"),
    ("a.mov", bytes(3) + b"\x14ftypqt  " + bytes(50), "video"),
    ("a.dcm", bytes(128) + b"DICM" + bytes(50), "dicom"),
    ("a.pdf", bytes(range(256)) * 4, None),
    ("a.pdf", b"", None),
]


@pytest.mark.parametrize(("name", "data", "kind"), SNIFFED, ids=[f"{i}-{k}" for i, (_, _, k) in enumerate(SNIFFED)])
def test_sniff_tells_what_a_file_is_from_its_content(name, data, kind):
    assert formats.sniff(name, data) == kind


def test_a_delimited_text_is_a_table_only_when_its_name_says_so():
    assert formats.sniff("a.csv", b"una sola colonna\naltra riga\n") == "txt"
    assert formats.sniff("a.csv", b"a;b\n1;2\n") == "csv"
    assert formats.sniff("a.tsv", b"a\tb\n1\t2\n") == "csv"


def test_the_media_type_comes_from_the_content_too():
    assert formats.mime_of("a.docx", fx.PDF) == "application/pdf"
    assert formats.mime_of("a.pdf", fx.PNG) == "image/png"
    assert formats.mime_of("a.bin", fx.eml()) == "message/rfc822"
    assert formats.mime_of("a.bin", fx.xlsx()).endswith("spreadsheetml.sheet")
    assert formats.mime_of("a.bin", fx.msg()) == "application/vnd.ms-outlook"
    assert formats.mime_of("IMG.jpg", HEIC) == "image/heic"
    assert formats.mime_of("a.mp3", b"ID3" + bytes(100)) == "audio/mpeg"
    assert formats.mime_of("a.unknown", bytes(range(256)) * 4) == "application/octet-stream"


# ---- R1: what each format gives ---------------------------------------------------------------------------------

def test_xlsx_gives_a_unit_per_sheet_with_dates_amounts_and_booleans_as_an_italian_would_read_them():
    out = read("spese.xlsx", fx.xlsx())
    assert out.unit == "sheet"
    assert out.units == ["Foglio: Spese\nData;Importo;Causale\n01/01/2024;1.234,50 €;Acconto\n7;;Rossi & Bianchi\nVERO;;25%",
                         "Foglio: Parti\nParte;Mario Rossi",
                         "Foglio: Bozza (nascosto)\nsegreto"]
    assert out.text == "\n\n".join(out.units)
    assert out.notes == ["Fogli nascosti presenti: Bozza"]
    assert out.complete
    assert out.parts == []


def test_pptx_follows_the_slide_order_of_the_presentation_and_keeps_the_speaker_notes():
    out = read("udienza.pptx", fx.pptx())
    assert out.unit == "slide"
    assert out.units == ["Diapositiva 1\nFatti di causa\nNotifica del 3 marzo\nNote del relatore: Ricordare la prescrizione",
                         "Diapositiva 2\nConclusioni\nSi chiede il rigetto"]
    assert out.notes == []


def test_odt_gives_headings_tabs_footnotes_and_tables():
    out = read("atto.odt", fx.odt())
    assert out.text == "Atto di citazione\nIl sig. Rossi\tcita\nil sig. Bianchi [nota: Art. 2043 c.c.].\n[Tabella]\nVoce | Euro\nFine"
    assert out.units is None
    assert out.complete


def test_ods_gives_a_unit_per_sheet_and_writes_a_repeated_row_as_many_times_as_it_is_repeated():
    out = read("spese.ods", fx.ods())
    assert out.units == ["Foglio: Spese\nVoce;Totale\nBollo;16,00\nBollo;16,00\nBollo;16,00"]
    assert out.unit == "sheet"
    assert out.complete


def test_odp_gives_a_unit_per_slide_and_the_speaker_notes():
    out = read("udienza.odp", fx.odp())
    assert out.units == ["Diapositiva 1\nApertura\nNote del relatore: Salutare", "Diapositiva 2\nChiusura"]
    assert out.unit == "slide"


def test_eml_gives_the_headers_the_body_and_each_attachment_and_forwarded_message_as_a_part():
    out = read("mail.eml", fx.eml())
    assert out.text == (
        'Da: "Avv. Anna Verdi" <anna@studio.example>\n'
        "A: collega@studio.example, Mario Rossi <mario@cliente.example>\n"
        "Cc: segreteria@studio.example\n"
        "Data: 05/03/2024 10:30 (+01:00)\n"  # the moment as it was sent, at the offset it was sent at
        "Oggetto: Perizia è pronta\n"
        "Allegati: perizia.pdf; Rinvio udienza.eml\n\n"
        "Buongiorno,\nin allegato la perizia.")
    assert [(n, m) for n, m, _ in out.parts] == [("perizia.pdf", "application/pdf"), ("Rinvio udienza.eml", "message/rfc822")]
    assert out.parts[0][2] == fx.PDF
    assert formats.sniff("Rinvio udienza.eml", out.parts[1][2]) == "eml"  # the caller can read the forwarded one again
    assert out.complete


def test_a_mail_saved_with_windows_line_ends_reads_the_same():
    assert read("mail.eml", fx.eml().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).text == read("mail.eml", fx.eml()).text


def test_a_pec_message_keeps_its_receipt_line_and_drops_the_detached_signature():
    from email.message import EmailMessage

    pec = EmailMessage()
    pec["From"], pec["To"], pec["Subject"] = "posta-certificata@pec.example", "avv@pec.example", "CONSEGNA: ricorso"
    pec["X-Ricevuta"] = "avvenuta-consegna"
    pec.set_content("Ricevuta di avvenuta consegna")
    pec.add_attachment(b"daticert", maintype="application", subtype="xml", filename="daticert.xml")
    pec.add_attachment(b"\x30\x80", maintype="application", subtype="pkcs7-signature", filename="smime.p7s")
    out = read("ricevuta.eml", pec.as_bytes())
    assert "Ricevuta PEC: avvenuta-consegna" in out.text
    assert part_names(out) == ["daticert.xml"]


def test_an_html_only_mail_is_read_as_text_and_a_logo_is_not_an_attachment():
    from email.message import EmailMessage

    html_mail = EmailMessage()
    html_mail["Subject"] = "Avviso"
    html_mail.set_content("<html><body><p>Gentile <b>cliente</b>,</p><p>udienza &egrave; fissata</p></body></html>", subtype="html")
    html_mail.add_related(b"\x89PNG" + bytes(100), maintype="image", subtype="png", cid="<logo>")
    out = read("avviso.eml", html_mail.as_bytes())
    assert out.text.endswith("Gentile cliente,\n\nudienza è fissata")
    assert out.parts == []


def test_rtf_is_decoded_with_its_code_page_unicode_escapes_and_groups():
    out = read("lettera.rtf", fx.RTF)
    assert out.text == "Caro Collega,\nil giudice ha rinviato l‘udienza. Perché € 100\t😀\nFine"  # the \info and \generator groups are not text
    assert out.complete


def test_rtf_skips_the_characters_a_unicode_escape_replaces():
    # "@" stands for a backslash: the escapes after it are the RTF ones
    skipping = rb"{\rtf1\ansi@uc2 a@u233\'e9\'e9b@uc0 c@u233 d}".replace(b"@", bytes([92]))
    assert read_as("rtf", "a.rtf", skipping).text == "aébcéd"  # two escapes follow the first é, none the second

def test_rtf_with_a_picture_says_it_could_not_transcribe_it():
    out = read_as("rtf", "a.rtf", rb"{\rtf1 testo{\pict\pngblip 89504e47}fine}")
    assert out.text == "testofine"
    assert out.notes == ["Immagini o oggetti incorporati non trascritti: consultare l'originale"]
    assert out.complete and out.omitted == ("image",)  # a picture is not text: the text is all there


def test_html_gives_readable_text_without_scripts_styles_or_comments():
    out = read("atto.html", fx.HTML)
    assert out.text == "Atto\n\nPrimo & secondo è qui\n\n- uno\n- due\n\nA | B"


def test_fatturapa_is_told_as_an_invoice_and_its_attachment_is_a_part():
    out = read("IT01234567890_00001.xml", fx.FATTURA.encode())
    assert out.text == (
        "Fattura elettronica (FatturaPA)\n"
        "Cedente/prestatore: Studio Legale Verdi, P.IVA IT01234567890, Via Roma 1, 00100 Roma (RM)\n"
        "Cessionario/committente: Mario Rossi, C.F. RSSMRA80A01H501U\n"
        "Documento TD06 (parcella) n. 12/A del 05/03/2024, divisa EUR\n"
        "Importo totale documento: 1.464,00 €\n"
        "Causale: Assistenza causa RG 123/2023\n"
        "Linee:\n"
        "1. Onorario — 1 × 1.200,00 € = 1.200,00 € (IVA 22%)\n"
        "Riepilogo IVA:\n"
        "- aliquota 22%: imponibile 1.200,00 €, imposta 264,00 €\n"
        "Pagamento: bonifico, pagamento completo, scadenza 04/04/2024, 1.464,00 €, IBAN IT60X0542811101000000123456")
    assert out.parts == [("parcella.pdf", "application/pdf", fx.PDF)]


def test_a_plain_xml_is_one_line_per_element_with_its_path():
    out = read("dati.xml", b'<?xml version="1.0"?><fascicolo numero="12"><parte ruolo="attore">Rossi</parte><parte>Bianchi</parte></fascicolo>')
    assert out.text == "fascicolo (numero=12)\nfascicolo/parte: Rossi (ruolo=attore)\nfascicolo/parte: Bianchi"


def test_an_xml_that_is_not_well_formed_is_read_as_text_and_says_so():
    out = read_as("xml", "rotto.xml", b"<a><b>testo</a>")
    assert "testo" in out.text
    assert out.notes == ["XML non valido: letto come testo"]


def test_csv_in_the_windows_code_page_with_the_italian_delimiter():
    out = read("movimenti.csv", fx.CSV)
    assert out.text == "Data;Descrizione;Importo\n05/03/2024;Perché è così;1.234,50\n06/03/2024;Città;99,00"


@pytest.mark.parametrize(("raw", "expected"), [
    (b"a,b\n1,2\n3,4\n", "a;b\n1;2\n3;4"),
    (b"a\tb\n1\t2\n3\t4\n", "a;b\n1;2\n3;4"),
    ("\ufeffnome;città\nRossi;Roma\n".encode(), "nome;città\nRossi;Roma"),
    (b'nome;nota\nRossi;"a;b ""c"""\n\n;;\nBianchi;x\n', 'nome;nota\nRossi;a;b "c"\nBianchi;x'),
], ids=["comma", "tab", "utf8-bom", "quotes-and-empty-rows"])
def test_csv_delimiters_encodings_and_quoting(raw, expected):
    assert read_as("csv", "a.csv", raw).text == expected


def test_plain_text_is_decoded_by_bom_then_utf8_then_the_windows_code_page():
    assert read_as("txt", "a.txt", "Perché".encode("utf-16")).text == "Perché"
    assert read_as("txt", "a.txt", "Perché".encode()).text == "Perché"
    assert read_as("txt", "a.txt", "Perché".encode("cp1252")).text == "Perché"


def test_a_zip_gives_each_file_as_a_part_and_leaves_out_the_noise_of_the_systems():
    data = fx.build_zip({"fascicolo/atto.pdf": fx.PDF, "fascicolo/note.txt": "uno", "fascicolo/": "", "__MACOSX/fascicolo/._atto.pdf": "x",
                         "fascicolo/.DS_Store": "x", "Thumbs.db": "x", "vuoto.txt": ""})
    out = read("fascicolo.zip", data)
    assert [(n, m) for n, m, _ in out.parts] == [("fascicolo/atto.pdf", "application/pdf"), ("fascicolo/note.txt", "text/plain")]
    assert out.text == "Archivio ZIP con 2 file:\n- fascicolo/atto.pdf\n- fascicolo/note.txt"
    assert out.complete


def test_a_zip_with_names_that_climb_out_of_a_directory_gives_names_that_do_not(monkeypatch):
    def forbidden(*_a, **_k):
        raise AssertionError("an archive entry was written to disk")

    monkeypatch.setattr(zipfile.ZipFile, "extract", forbidden)
    monkeypatch.setattr(zipfile.ZipFile, "extractall", forbidden)
    data = fx.build_zip({"../../evil.txt": "1", "/abs/olute.txt": "2", "a/../../b.txt": "3", "c:/windows/d.txt": "4"})
    names = part_names(read("slip.zip", data))
    assert len(names) == 4
    assert not any(".." in n.split("/") or n.startswith("/") for n in names)
    assert names[:3] == ["evil.txt", "abs/olute.txt", "a/b.txt"]


def test_an_archive_with_an_encrypted_entry_reads_the_others_and_says_which_it_could_not():
    data = fx.patch_directory(fx.build_zip({"aperto.txt": "uno", "segreto.pdf": fx.PDF}), "segreto.pdf", flags=0x1)
    out = read("misto.zip", data)
    assert part_names(out) == ["aperto.txt"]
    assert out.notes == ["1 file protetti da password non letti: segreto.pdf"]
    assert not out.complete
    with pytest.raises(guard.Refused):
        guard.Archive(data).read("segreto.pdf")


def test_a_zip_with_more_files_than_the_case_file_can_hold_stops_at_the_limit_and_says_so():
    out = read("tanti.zip", fx.build_zip({f"{i}.txt": "x" for i in range(5)}), limits=Limits(max_parts=3))
    assert len(out.parts) == 3
    assert out.notes == ["Archivio oltre 3 file: i seguenti non letti"]
    assert not out.complete


# ---- R2: Outlook, photos, envelopes, media, the old Office formats --------------------------------------------------

def test_msg_gives_the_headers_the_body_the_attachment_and_the_message_inside_it():
    out = read("atto.msg", fx.msg())
    assert out.text == (
        "Da: Anna Verdi <anna@studio.example>\n"
        "A: Mario Rossi <mario@cliente.example>\n"
        "Cc: Segreteria <segreteria@studio.example>\n"
        "Data: 05/03/2024 09:30 (UTC)\n"
        "Oggetto: Atto di citazione\n"
        "Allegati: atto.pdf\n\n"
        "Buongiorno,\nin allegato l'atto.\n\n"
        "— messaggio incorporato: Rinvio —\n"
        "Oggetto: Rinvio\n\n"
        "Rinviata al 9 maggio.")
    assert out.parts == [("atto.pdf", "application/pdf", fx.PDF)]
    assert out.complete


def test_msg_with_only_the_compressed_rtf_body_is_decompressed_and_read():
    rtf = rb"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0 Arial;}}\f0 Il termine \'e8 scaduto\par}"
    box = fx.msg(inner=False, body_streams={"__substg1.0_10090102": fx.lzfu(rtf)})
    assert read("a.msg", box).text.endswith("Il termine è scaduto")


def test_compressed_rtf_round_trips_through_the_window_the_dictionary_and_the_end_marker():
    assert len(fx.LZFU_DICTIONARY) == 207
    short = rb"{\rtf1\ansi\ansicpg1252\deff0 Ciao \'e8 mondo\par}"
    assert mail.lzfu(fx.lzfu(short)) == short
    long = rb"{\rtf1\ansi " + b"".join(b"Il giudice %d ha rinviato l'udienza al %d maggio. " % (i, i % 28 + 1) for i in range(150)) + rb"\par}"
    assert len(long) > 4096  # the window wraps
    assert mail.lzfu(fx.lzfu(long)) == long
    assert mail.lzfu(fx.uncompressed_rtf(short)) == short


def test_a_photo_in_heic_becomes_a_png_for_the_ocr():
    out = read("IMG_0001.heic", HEIC)
    assert [(n, m) for n, m, _ in out.parts] == [("IMG_0001.png", "image/png")]
    assert out.parts[0][2].startswith(b"\x89PNG")
    assert out.notes == ["Foto HEIC convertita in PNG per la lettura con OCR"]
    from PIL import Image

    assert Image.open(io.BytesIO(out.parts[0][2])).size == (64, 48)


@pytest.mark.parametrize("make", [
    pytest.param(lambda c: fx.p7m(c), id="definite"),
    pytest.param(lambda c: fx.p7m(c, chunked=True), id="chunked"),
    pytest.param(lambda c: fx.p7m(c, indefinite=True), id="indefinite"),
])
def test_a_p7m_gives_its_content_under_the_name_without_the_extension(make):
    out = read_as("p7m", "contratto.pdf.p7m", make(fx.PDF))
    assert out.parts == [("contratto.pdf", "application/pdf", fx.PDF)]
    assert out.notes == ["Documento firmato digitalmente: firma non verificata"]
    assert out.text == ""


def test_a_p7m_without_a_name_takes_the_extension_of_what_it_holds():
    assert part_names(read_as("p7m", "firma.p7m", fx.p7m(fx.PDF))) == ["firma.pdf"]
    assert part_names(read_as("p7m", "firma.p7m", fx.p7m(fx.PNG))) == ["firma.png"]


def test_a_p7m_in_pem_or_base64_is_read_as_well():
    import base64

    body = base64.encodebytes(fx.p7m(fx.PDF * 3))
    for wrapped in (body, b"-----BEGIN PKCS7-----\n" + body + b"-----END PKCS7-----\n"):
        out = read_as("p7m", "a.pdf.p7m", wrapped)
        assert [(n, len(d)) for n, _, d in out.parts] == [("a.pdf", len(fx.PDF * 3))]


def test_a_tsd_gives_the_document_under_the_name_the_stamp_gives_it():
    out = read("marca.tsd", fx.tsd(fx.PDF, "contratto.pdf"))
    assert out.parts == [("contratto.pdf", "application/pdf", fx.PDF)]
    assert out.notes == ["Marca temporale: validità non verificata"]


def test_a_p7m_that_cannot_be_opened_is_a_note_and_the_second_try_is_openssl(monkeypatch):
    monkeypatch.setattr(signed, "openssl", lambda data: None)
    out = read_as("p7m", "x.p7m", b"\x30\x84\xff\xff\xff\xffgarbage")
    assert out.notes == ["busta firmata .p7m non apribile"]
    assert not out.complete
    monkeypatch.setattr(signed, "openssl", lambda data: fx.PDF)
    again = read_as("p7m", "x.pdf.p7m", b"\x30\x84\xff\xff\xff\xffgarbage")
    assert again.parts == [("x.pdf", "application/pdf", fx.PDF)]


@pytest.mark.skipif(shutil.which("openssl") is None, reason="openssl is not installed")
def test_a_p7m_signed_by_openssl_is_read_with_its_certificate_and_signer_info(tmp_path):
    def openssl(*args: str, data: bytes | None = None) -> bytes:
        done = subprocess.run(["openssl", *args], cwd=tmp_path, input=data, capture_output=True, check=True, timeout=60)
        return done.stdout

    openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "k.pem", "-out", "c.pem", "-subj", "/CN=Studio Verdi", "-days", "2")
    signed_der = openssl("cms", "-sign", "-nodetach", "-binary", "-signer", "c.pem", "-inkey", "k.pem", "-outform", "DER", data=fx.PDF)
    assert formats.sniff("atto.pdf.p7m", signed_der) == "p7m"
    out = read_as("p7m", "atto.pdf.p7m", signed_der)
    assert out.parts == [("atto.pdf", "application/pdf", fx.PDF)]
    assert signed.openssl(signed_der) == fx.PDF  # the second try reads the same file


@pytest.mark.parametrize(("name", "data", "kind"), [
    ("a.mp3", b"ID3" + bytes(100), "audio"), ("a.mp4", bytes(3) + b"\x18ftypisom" + bytes(50), "video"),
    ("a.dcm", bytes(128) + b"DICM" + bytes(50), "dicom")])
def test_audio_video_and_dicom_are_kept_and_say_they_are_not_text(name, data, kind):
    out = read(name, data)
    assert formats.sniff(name, data) == kind
    assert out.notes == ["file conservato, contenuto non leggibile come testo"]
    assert out.text == "" and not out.complete


def test_a_password_protected_office_file_says_so():
    out = read("a.xlsx", fx.cfb({"EncryptedPackage": bytes(5000), "EncryptionInfo": bytes(100)}))
    assert out.notes == ["file protetto da password: non leggibile"]
    assert not out.complete


def test_another_office_package_is_unsupported_and_says_so():
    out = read("a.vsdx", fx.build_zip({"[Content_Types].xml": "<Types/>", "visio/document.xml": "<v/>"}))
    assert out.notes == ["formato Office non supportato: consultare l'originale"]


# ---- LibreOffice: the plumbing with a stand-in, then the real thing -----------------------------------------------

CONVERTS = '''
import json, os, pathlib, sys
args = sys.argv[1:]
outdir = pathlib.Path(args[args.index("--outdir") + 1])
source = pathlib.Path(args[-1])
seen = {"args": args, "secret": os.environ.get("CALLER_SECRET"), "home": os.environ.get("HOME")}
pathlib.Path(__file__).with_name("seen.json").write_text(json.dumps(seen))
(outdir / (source.stem + ".pdf")).write_bytes(b"%PDF-1.4 converted " + source.read_bytes())
'''

HANGS = '''
import pathlib, time
beat = pathlib.Path(__file__).with_name("beat.txt")
for _ in range(600):
    with beat.open("a") as f:
        f.write("x")
    time.sleep(0.2)
'''


def test_the_converter_is_run_with_a_fresh_profile_a_deadline_and_a_directory_that_goes_away(tmp_path, monkeypatch):
    import json

    monkeypatch.setenv("CALLER_SECRET", "must not reach LibreOffice")
    old = fx.cfb({"WordDocument": b"old word " * 600})
    out = read("verbale.doc", old, LibreOffice(fx.fake_soffice(tmp_path, CONVERTS)))
    assert out.parts == [("verbale.pdf", "application/pdf", b"%PDF-1.4 converted " + old)]
    assert out.notes == ["Convertito con LibreOffice in PDF per la lettura: impaginazione approssimativa"]
    seen = json.loads((tmp_path / "seen.json").read_text())
    args = seen["args"]
    assert args[:3] == ["--headless", "--norestore", "--nolockcheck"]
    assert args[3].startswith("-env:UserInstallation=file:///")
    assert args[4:6] == ["--convert-to", "pdf"]
    outdir = Path(args[args.index("--outdir") + 1])
    assert args[-1] == str(outdir / "input.doc")
    assert seen["secret"] is None and seen["home"] == str(outdir)  # nothing of the caller's environment but paths
    assert not outdir.exists()  # the directory the file was written to is gone


def test_a_profile_template_is_copied_into_each_fresh_profile(tmp_path):
    template = tmp_path / "template"
    (template / "user").mkdir(parents=True)
    (template / "user" / "registrymodifications.xcu").write_text("<items/>")
    script = CONVERTS.replace("seen = {", "seen = {\"profile\": sorted(p.name for p in (outdir / \"profile\" / \"user\").iterdir()), ")
    read("verbale.doc", fx.cfb({"WordDocument": bytes(5000)}), LibreOffice(fx.fake_soffice(tmp_path, script), str(template)))
    assert __import__("json").loads((tmp_path / "seen.json").read_text())["profile"] == ["registrymodifications.xcu"]


def test_a_converter_that_never_finishes_is_killed_with_everything_it_started(tmp_path):
    start = time.perf_counter()
    out = read("verbale.doc", fx.cfb({"WordDocument": bytes(5000)}), LibreOffice(fx.fake_soffice(tmp_path, HANGS), timeout_s=2))
    assert time.perf_counter() - start < 30
    assert out.notes == ["DOC: conversione interrotta dopo 2 secondi"]
    assert not out.complete
    beat = tmp_path / "beat.txt"
    before = beat.stat().st_size
    time.sleep(1.0)
    assert beat.stat().st_size == before  # nothing is still running: the process the launcher started was killed too


def test_a_converter_that_makes_nothing_says_the_file_is_damaged(tmp_path):
    out = read("verbale.doc", fx.cfb({"WordDocument": bytes(5000)}), LibreOffice(fx.fake_soffice(tmp_path, "import sys\nsys.exit(1)\n")))
    assert out.notes == ["DOC: file danneggiato o non convertibile"]
    assert not out.complete


def test_without_a_converter_the_old_formats_say_so(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    assert LibreOffice().launcher() is None and LibreOffice(str(tmp_path / "missing")).launcher() is None
    for converter in (None, LibreOffice(), LibreOffice(str(tmp_path / "missing"))):
        for name, stream, label in (("a.doc", "WordDocument", "DOC"), ("a.xls", "Workbook", "XLS"), ("a.ppt", "PowerPoint Document", "PPT")):
            out = read(name, fx.cfb({stream: bytes(5000)}), converter)
            assert out.notes == [f"{label}: convertitore non installato (LibreOffice)"]
            assert not out.complete and not out.parts


def test_an_office_file_the_readers_cannot_parse_goes_to_the_converter_but_a_hostile_one_does_not(monkeypatch):
    tried: list[str] = []
    monkeypatch.setattr(formats, "convert", lambda kind, name, data, locale, converter: tried.append(kind) or formats.Read(notes=["via convertitore"]))
    broken = fx.build_zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook", "xl/worksheets/sheet1.xml": "<w"})
    assert read_as("xlsx", "rotto.xlsx", broken).notes == ["via convertitore"]
    assert tried == ["xlsx"]
    bomb = fx.build_zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": bytes(8 * MB)})
    assert read_as("xlsx", "bomba.xlsx", bomb).notes == ["archivio con compressione anomala (zip bomb)"]
    dtd = fx.xlsx(first='<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><worksheet/>')
    assert read_as("xlsx", "dtd.xlsx", dtd).notes == ["XML con DTD rifiutato"]
    assert tried == ["xlsx"]  # a file that attacks is refused, never handed to a bigger program


def libreoffice_makes(source: bytes, extension: str, target: str) -> bytes:
    return REAL.convert(source, extension, target)


def pdf_text(pdf: bytes) -> str:
    import pypdfium2

    document = pypdfium2.PdfDocument(pdf)
    return "\n".join(page.get_textpage().get_text_range() for page in document)


needs_soffice = pytest.mark.skipif(REAL.launcher() is None, reason="LibreOffice is not installed (set $SOFFICE)")


@needs_soffice
def test_a_doc_made_by_libreoffice_is_read_back_as_a_pdf_with_its_text():
    pytest.importorskip("pypdfium2")
    old = libreoffice_makes(fx.odt(), ".odt", "doc")
    assert formats.sniff("atto.doc", old) == "doc"
    out = read("atto.doc", old)
    assert [(n, m) for n, m, _ in out.parts] == [("atto.pdf", "application/pdf")]
    text = pdf_text(out.parts[0][2])
    assert "Atto di citazione" in text and "Art. 2043 c.c." in text


@needs_soffice
@pytest.mark.parametrize(("source", "extension", "target", "kind"), [
    pytest.param(fx.ods(trailing=False), ".ods", "xls", "xls", id="xls"),
    pytest.param(fx.odp(), ".odp", "ppt", "ppt", id="ppt"),
])
def test_the_old_excel_and_powerpoint_files_libreoffice_makes_are_recognised_by_their_streams(source, extension, target, kind):
    old = libreoffice_makes(source, extension, target)
    assert formats.sniff("senza-estensione", old) == kind  # the converter to PDF is the one tested above: Calc takes a minute to print


# ---- hostile files: each guard, with the limit that stops the file and the proof that the limit is what did -------------

def test_a_zip_bomb_by_ratio_is_refused_and_a_raised_limit_reads_it():
    bomb = fx.build_zip({"bomb.txt": bytes(8 * MB)})
    assert len(bomb) < 20_000
    out, seconds = timed("bomba.zip", bomb)
    assert seconds < FAST
    refused(out, "archivio con compressione anomala (zip bomb)")
    raised = Limits(max_zip_ratio=100_000)
    assert [(n, len(d)) for n, _, d in read("bomba.zip", bomb, limits=raised).parts] == [("bomb.txt", 8 * MB)]


def test_a_zip_bomb_by_total_size_is_refused_before_anything_is_read():
    forged = fx.build_zip({f"{i}.bin": b"x" * 100 for i in range(3)})
    for i in range(3):  # three entries that claim 90 MB each, at a ratio of 45: the ratio guard lets each of them through
        forged = fx.patch_directory(forged, f"{i}.bin", sizes=(2 * MB, 90 * MB))
    out, seconds = timed("totale.zip", forged)
    assert seconds < FAST
    refused(out, "archivio troppo grande una volta decompresso")
    with guard.within(Limits(max_zip_total=10**12)):
        assert guard.Archive(forged).names() == ["0.bin", "1.bin", "2.bin"]


def test_a_zip_with_too_many_entries_is_refused_and_a_raised_limit_reads_them():
    many = fx.build_zip({f"{i}.txt": "x" for i in range(1001)})
    out, seconds = timed("troppi.zip", many)
    assert seconds < FAST
    refused(out, "archivio con troppi file")
    raised = Limits(max_zip_entries=5000)
    assert len(read("troppi.zip", many, limits=raised).parts) == guard.LIMITS.max_parts  # then the parts limit stops it
    word = fx.build_zip({"word/document.xml": "<w:document/>", **{f"{i}.txt": "x" for i in range(1001)}})
    assert (formats.sniff("a.docx", word), formats.sniff("a.docx", word, limits=raised)) == ("zip", "docx")


def test_a_zip_whose_end_record_undercounts_is_refused_before_zipfile_builds_an_object_for_each_entry(monkeypatch):
    liar = bytearray(fx.build_zip({f"{i}": "" for i in range(20_000)}))
    end = liar.rfind(b"PK\x05\x06")
    liar[end + 8:end + 12] = (1).to_bytes(2, "little") * 2  # "1 entry on this disk, 1 in all"

    def never(*_args, **_kwargs):
        raise AssertionError("zipfile built the directory of an archive that says it is huge")

    monkeypatch.setattr(guard.zipfile, "ZipFile", never)
    with pytest.raises(guard.Refused, match="^zip_too_many_entries$"):
        guard.Archive(bytes(liar))
    monkeypatch.undo()
    monkeypatch.setattr(guard, "ZIP_CD_ENTRY_BYTES", 10_000)  # without the directory size guard, only the later count stops it
    with pytest.raises(guard.Refused, match="^zip_too_many_entries$"):
        guard.Archive(bytes(liar))


def test_an_undercounted_directory_of_a_modest_size_is_still_counted_when_zipfile_lists_it():
    liar = bytearray(fx.build_zip({f"{i}": "x" for i in range(1001)}))
    end = liar.rfind(b"PK\x05\x06")
    liar[end + 8:end + 12] = (1).to_bytes(2, "little") * 2  # the end record says 1 entry; the directory, 50 KB, holds 1001
    with pytest.raises(guard.Refused, match="^zip_too_many_entries$"):
        guard.Archive(bytes(liar))
    with guard.within(Limits(max_zip_entries=2000)):
        assert len(guard.Archive(bytes(liar)).names()) == 1001


def bomb_xml(depth: int) -> bytes:
    return b"<a>" * depth + b"fondo" + b"</a>" * depth


ENTITIES = '<!DOCTYPE lolz [<!ENTITY a "AAAA"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><lolz>&b;</lolz>'
ENCODINGS = ["utf-8", "utf-16", "utf-16-le", "utf-16-be"]


@pytest.mark.parametrize("encoding", ENCODINGS)
def test_a_dtd_with_entities_is_refused_in_every_encoding_and_read_once_the_guard_is_off(encoding, monkeypatch):
    declared = '<?xml version="1.0" encoding="UTF-16"?>' if encoding == "utf-16" else ""
    hostile = (declared + ENTITIES).encode(encoding)
    out = read_as("xml", "lolz.xml", hostile)
    refused(out, "XML con DTD rifiutato")
    monkeypatch.setattr(guard, "refuse_dtd", lambda data: None)
    assert "AAAA" in read_as("xml", "lolz.xml", hostile).text  # the entity expands: only the guard stood in the way


def test_a_dtd_is_refused_inside_each_container_that_holds_xml(tmp_path):
    xml = ('<?xml version="1.0"?>' + ENTITIES).replace("<lolz>&b;</lolz>", "<worksheet/>")
    assert read_as("xlsx", "a.xlsx", fx.xlsx(first=xml)).notes == ["XML con DTD rifiutato"]
    odt = fx.build_zip({"mimetype": "application/vnd.oasis.opendocument.text", "content.xml": xml}, stored=("mimetype",))
    assert read_as("odt", "a.odt", odt).notes == ["XML con DTD rifiutato"]
    ods = fx.build_zip({"mimetype": "application/vnd.oasis.opendocument.spreadsheet", "content.xml": xml}, stored=("mimetype",))
    assert read_as("ods", "a.ods", ods).notes == ["XML con DTD rifiutato"]
    fattura = fx.FATTURA.replace("<p:FatturaElettronica", ENTITIES.split("]>")[0] + "]><p:FatturaElettronica", 1)
    assert read_as("xml", "f.xml", fattura.encode()).notes == ["XML con DTD rifiutato"]


def test_ten_thousand_levels_of_xml_are_refused_and_a_raised_limit_reads_them():
    out, seconds = timed("fondo.xml", b'<?xml version="1.0"?>' + bomb_xml(10_000))
    assert seconds < FAST
    refused(out, "XML con annidamento eccessivo")
    deeper = Limits(max_xml_depth=20_000)
    assert read("fondo.xml", b'<?xml version="1.0"?>' + bomb_xml(10_000), limits=deeper).text.endswith(": fondo")


def test_a_million_elements_are_refused_where_a_raised_limit_reads_them():
    wide = b'<?xml version="1.0"?><r>' + b"<e>x</e>" * 5000 + b"</r>"
    refused(read("largo.xml", wide, limits=Limits(max_tree_elements=1000)), "XML con troppi elementi")
    assert read("largo.xml", wide).text.count("r/e: x") == 5000


def test_ten_thousand_levels_of_html_are_read_without_recursion_and_in_linear_time():
    out, seconds = timed("fondo.html", b"<html>" + b"<div>" * 10_000 + b"fondo" + b"</div>" * 10_000)
    assert out.text == "fondo"
    assert seconds < FAST


@pytest.mark.parametrize("payload", [b"<!--" * 50_000, b"<" * 200_000, b"<a " * 100_000, b"&" * 200_000, b"<![CDATA[" * 30_000,
                                     b"<script>" + b"<!--" * 50_000, b"<a b='" * 50_000, b"</" * 100_000],
                         ids=["comments", "lt", "open-tags", "amp", "cdata", "script", "quotes", "end-tags"])
def test_html_that_makes_the_standard_parser_quadratic_is_read_in_linear_time(payload):
    out, seconds = timed("ostile.html", b"<html><body>" + payload)
    assert seconds < FAST
    assert out.complete


def test_ten_thousand_nested_rtf_groups_are_refused_and_a_raised_limit_reads_them():
    deep = rb"{\rtf1 " + b"{" * 10_000 + b"x" + b"}" * 10_000 + b"}"
    out, seconds = timed("fondo.rtf", deep)
    assert seconds < FAST
    refused(out, "RTF con troppi gruppi annidati")
    assert read("fondo.rtf", deep, limits=Limits(max_rtf_depth=20_000)).text == "x"


def test_rtf_with_unbalanced_groups_is_read_as_far_as_it_goes_and_says_so():
    assert read_as("rtf", "a.rtf", rb"{\rtf1 a}}}}b").text == "ab"
    assert read_as("rtf", "a.rtf", rb"{\rtf1 a}}}}b").notes == ["RTF con gruppi non bilanciati: letto il possibile"]
    open_ended = read_as("rtf", "a.rtf", rb"{\rtf1 {a{b")
    assert open_ended.text == "ab"
    assert open_ended.notes == ["RTF con gruppi non chiusi: letto il possibile"]


def test_an_rtf_binary_run_is_skipped_by_its_length_and_never_read_as_text():
    out = read_as("rtf", "a.rtf", rb"{\rtf1 prima{\*\blob \bin5 {}\}x}dopo}")
    assert out.text == "primadopo"
    assert read_as("rtf", "a.rtf", rb"{\rtf1 a\bin99999999999 b").text == "a"


def nested_mime(depth: int) -> bytes:
    boundaries = "".join(f"Content-Type: multipart/mixed; boundary=b{i}\r\n\r\n--b{i}\r\n" for i in range(depth))
    return f"From: a@b.example\r\nSubject: x\r\nMIME-Version: 1.0\r\n{boundaries}Content-Type: text/plain\r\n\r\nfondo\r\n".encode()


def test_ten_thousand_nested_mime_parts_are_refused_before_the_parser_costs_more_than_a_second():
    out, seconds = timed("fondo.eml", nested_mime(10_000))
    assert seconds < FAST
    refused(out, "messaggio con troppi livelli annidati")


def test_mime_parts_nested_deeper_than_the_limit_are_refused_and_a_raised_limit_reads_them():
    deeper = nested_mime(guard.LIMITS.max_mime_depth + 8)  # deep enough for the limit, shallow enough for the parser
    refused(read("fondo.eml", deeper), "messaggio con troppi livelli annidati")
    raised = Limits(max_mime_depth=guard.LIMITS.max_mime_depth + 16)
    assert read("fondo.eml", deeper, limits=raised).text.endswith("fondo")


def test_every_byte_read_from_an_archive_is_counted_against_the_total_it_was_opened_with():
    with guard.within(Limits(max_zip_total=15_000)):
        archive = guard.Archive(fx.build_zip({"a.txt": b"x" * 10_000}))
    assert len(archive.read("a.txt")) == 10_000
    with pytest.raises(guard.Refused, match="^zip_too_large$"):
        archive.read("a.txt")  # the second reading would take it past 15 000 bytes in all


def test_limits_hold_for_the_call_they_are_passed_to_and_for_no_other_thread():
    # Until 0.3.0 the limits were module attributes: one consumer that raised one raised it for every other.
    many = fx.build_zip({f"{i}.txt": "x" for i in range(5)})
    assert len(read("tanti.zip", many, limits=Limits(max_parts=3)).parts) == 3
    assert len(read("tanti.zip", many).parts) == 5 and guard.limits() is guard.LIMITS
    with guard.within(Limits(max_parts=3)), ThreadPoolExecutor(1) as other:
        beside = other.submit(lambda: len(read("tanti.zip", many).parts)).result()
        assert len(read("tanti.zip", many).parts) == 3
    assert beside == 5


def test_a_bomb_inside_an_office_package_is_refused_and_not_handed_to_the_converter(monkeypatch):
    monkeypatch.setattr(formats, "convert", lambda *a: pytest.fail("a hostile file reached LibreOffice"))
    bomb = fx.build_zip({"[Content_Types].xml": "<Types/>", "xl/workbook.xml": "<workbook/>", "xl/worksheets/sheet1.xml": bytes(8 * MB)})
    refused(read("bomba.xlsx", bomb), "archivio con compressione anomala (zip bomb)")


def test_a_p7m_with_ten_thousand_open_ended_elements_is_refused_in_a_blink(monkeypatch):
    monkeypatch.setattr(signed, "openssl", lambda data: None)
    deep = b"\x30\x80" * 10_000
    out = read_as("p7m", "a.p7m", deep)
    assert out.notes == ["busta con annidamento eccessivo"]
    assert not out.complete


def test_a_truncated_or_forged_msg_is_a_note_and_never_an_exception():
    whole = fx.msg()
    for cut in (600, 3000, len(whole) - 700):
        out = read_as("msg", "a.msg", whole[:cut])
        assert out.notes == ["MSG: file danneggiato o troppo grande"]
        assert not out.complete
    assert read_as("msg", "a.msg", bytes.fromhex("d0cf11e0a1b11ae1") + bytes(600)).notes == ["MSG: file danneggiato o troppo grande"]


def test_a_forged_heic_is_a_note_and_never_an_exception():
    assert read_as("heic", "a.heic", HEIC[:100]).notes == ["Immagine HEIC: file danneggiato o troppo grande"]
    assert read_as("heic", "a.heic", b"\0\0\0\x18ftypheic" + bytes(100)).notes == ["Immagine HEIC: file danneggiato o troppo grande"]


def test_a_heic_of_more_pixels_than_the_limit_is_refused_before_it_is_decoded():
    refused(read("a.heic", HEIC, limits=Limits(max_image_pixels=64 * 48 - 1)), "immagine HEIC troppo grande")
    assert len(read("a.heic", HEIC, limits=Limits(max_image_pixels=64 * 48)).parts) == 1


def test_a_text_longer_than_the_limit_is_cut_at_a_line_and_says_so():
    out = read_as("txt", "a.txt", b"riga di testo\n" * 50, limits=Limits(max_text_chars=100))
    assert out.text == "\n".join(["riga di testo"] * 7)
    assert out.notes == ["Testo troncato oltre 100 caratteri"]
    assert not out.complete


def test_a_workbook_with_more_cells_than_the_limit_is_cut_at_a_sheet_and_says_so():
    out = read("a.xlsx", fx.xlsx(), limits=Limits(max_cells=3))
    assert out.units == ["Foglio: Spese\nData;Importo;Causale"]
    assert out.notes == ["Foglio Spese e i seguenti troncati: troppe celle o troppo testo"]
    assert not out.complete


def test_a_sheet_with_a_hundred_thousand_identical_rows_writes_a_thousand_and_says_so():
    out = read("a.ods", fx.ods(repeat=100_000))
    assert out.text.count("Bollo;16,00") == guard.LIMITS.max_repeat
    assert out.notes == ["Righe identiche ripetute oltre 1.000 volte: le copie in eccesso non sono riportate"]
    assert not out.complete


def test_a_csv_with_a_cell_longer_than_the_csv_module_allows_is_read_as_text():
    out = read_as("csv", "a.csv", b"a;b\n" + b"x" * 200_000 + b";2\n")
    assert out.notes == ["CSV con celle troppo lunghe: letto come testo"]
    assert out.text.startswith("a;b\nxxxx")


def test_nothing_the_readers_do_leaves_a_file_behind(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, data in (("a.zip", fx.build_zip({"a.txt": "1"})), ("a.xlsx", fx.xlsx()), ("a.msg", fx.msg()), ("a.eml", fx.eml()),
                       ("a.p7m", fx.p7m(fx.PDF)), ("a.heic", HEIC), ("a.rtf", fx.RTF)):
        read(name, data)
    assert list(tmp_path.iterdir()) == []
