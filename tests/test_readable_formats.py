"""Every file the app lets a lawyer add is read by the case file (rfc/051): one real file per extension the server
declares, through `extract` as an upload goes, and the files inside mails, archives and envelopes read as part of the
one that holds them."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from email import message_from_bytes, policy
from pathlib import Path

import pytest
from fixtures.formats import builders as fx
from PIL import Image
from test_formats import fake_soffice, heic_photo
from test_sources import sample_pdf

from paperagent_server.casefile import fascicolo, formats
from paperagent_server.casefile.fascicolo import OCR_PENDING, Extracted, _ocr_left

PDF_TEXT = "fattura 17"
CONVERTED = "Convertito con LibreOffice in PDF per la lettura: impaginazione approssimativa"
NO_OCR = "immagine non letta (OCR non installato)"
KEPT = "file conservato, contenuto non leggibile come testo"
# A LibreOffice that turns any file into the sample PDF.
CONVERTS = '''
import pathlib, sys
args = sys.argv[1:]
outdir = pathlib.Path(args[args.index("--outdir") + 1])
(outdir / (pathlib.Path(args[-1]).stem + ".pdf")).write_bytes(pathlib.Path(__file__).with_name("sample.pdf").read_bytes())
'''


def docx(text: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/'
                                                'package/2006/content-types"/>')
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/'
                                              f'2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body>'
                                              "</w:document>")
    return out.getvalue()


def picture(form: str) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (255, 255, 255)).save(out, form)
    return out.getvalue()


def ftyp(brand: bytes) -> bytes:
    return b"\x00\x00\x00\x18ftyp" + brand + bytes(12)


# Per extension: the bytes of a real file, and what its reading must hold - a phrase of its text, or a note.
SAMPLES: dict[str, tuple[Callable[[], bytes], str]] = {
    "pdf": (sample_pdf, PDF_TEXT),
    "docx": (lambda: docx("Atto di precetto"), "Atto di precetto"),
    "xlsx": (fx.xlsx, "Foglio: Spese"),
    "pptx": (fx.pptx, "Fatti di causa"),
    "odt": (fx.odt, "Il sig. Rossi cita"),
    "ods": (fx.ods, "Bollo;16,00"),
    "odp": (fx.odp, "Apertura"),
    "rtf": (lambda: fx.RTF, "Caro Collega"),
    "eml": (fx.eml, "in allegato la perizia"),
    "m7m": (fx.eml, "in allegato la perizia"),
    "msg": (fx.msg, "in allegato l'atto"),
    "zip": (lambda: fx.build_zip({"memoria.pdf": sample_pdf()}), PDF_TEXT),
    "html": (lambda: fx.HTML, "Primo & secondo"),
    "htm": (lambda: fx.HTML, "Primo & secondo"),
    "xml": (lambda: fx.FATTURA.encode(), "Fattura elettronica (FatturaPA)"),
    "csv": (lambda: fx.CSV, "Perché è così"),
    "txt": (lambda: "Nota d'udienza: rinvio al 3 marzo".encode("cp1252"), "rinvio al 3 marzo"),
    "md": (lambda: b"# Promemoria\n\n- depositare la memoria\n", "depositare la memoria"),
    "p7m": (lambda: fx.p7m(sample_pdf()), PDF_TEXT),
    "tsd": (lambda: fx.tsd(sample_pdf()), PDF_TEXT),
    "doc": (lambda: fx.cfb({"WordDocument": bytes(5000)}), PDF_TEXT),
    "xls": (lambda: fx.cfb({"Workbook": bytes(5000)}), PDF_TEXT),
    "ppt": (lambda: fx.cfb({"PowerPoint Document": bytes(5000)}), PDF_TEXT),
    "png": (lambda: fx.PNG, NO_OCR),
    "jpg": (lambda: picture("JPEG"), NO_OCR),
    "jpeg": (lambda: picture("JPEG"), NO_OCR),
    "tif": (lambda: picture("TIFF"), NO_OCR),
    "tiff": (lambda: picture("TIFF"), NO_OCR),
    "gif": (lambda: picture("GIF"), NO_OCR),
    "bmp": (lambda: picture("BMP"), NO_OCR),
    "webp": (lambda: picture("WEBP"), NO_OCR),
    "heic": (heic_photo, NO_OCR),
    "heif": (heic_photo, NO_OCR),
    "dcm": (lambda: bytes(128) + b"DICM" + bytes(64), KEPT),
    "mp3": (lambda: b"ID3\x04\x00\x00" + bytes(200), KEPT),
    "wav": (lambda: b"RIFF\x24\x00\x00\x00WAVEfmt " + bytes(200), KEPT),
    "m4a": (lambda: ftyp(b"M4A "), KEPT),
    "mp4": (lambda: ftyp(b"isom"), KEPT),
    "mov": (lambda: ftyp(b"qt  "), KEPT),
}


@pytest.fixture
def converter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "sample.pdf").write_bytes(sample_pdf())
    monkeypatch.setenv("SOFFICE", fake_soffice(tmp_path, CONVERTS))
    monkeypatch.setattr(fascicolo, "ocr_available", lambda: False)


def test_every_type_the_app_offers_has_a_real_file_here() -> None:
    assert set(SAMPLES) == set(formats.ATTACHABLE)


@pytest.mark.parametrize("extension", sorted(formats.ATTACHABLE))
def test_a_real_file_of_every_type_the_app_offers_is_read(extension: str, converter: None) -> None:
    make, expected = SAMPLES[extension]
    out = fascicolo.extract(f"atto.{extension}", formats.ATTACHABLE[extension], make())
    assert expected in "\n".join(out.pages) + "\n" + "\n".join(out.notes), (extension, out.pages[:2], out.notes)


def test_a_pec_mail_reads_the_pdf_it_carries_as_sections_under_its_name(converter: None) -> None:
    message = message_from_bytes(fx.eml(nested=False, attach=False), policy=policy.default)
    message.add_attachment(sample_pdf(), maintype="application", subtype="pdf", filename="decreto.pdf")
    out = fascicolo.extract("pec.eml", "message/rfc822", message.as_bytes())
    attached = next(i for i, page in enumerate(out.pages) if page.startswith("— allegato: decreto.pdf —"))
    assert out.sections and "in allegato la perizia" in out.pages[0] and PDF_TEXT in out.pages[attached]
    assert [p["page"] for p in out.coverage()["pages"]] == list(range(1, len(out.pages) + 1))
    assert out.coverage()["complete"] and not out.coverage()["resumable"]


def test_a_signed_pdf_is_that_pdf_page_by_page(converter: None) -> None:
    signed = fascicolo.extract("ricorso.pdf.p7m", "application/pkcs7-mime", fx.p7m(sample_pdf()))
    plain = fascicolo.extract("ricorso.pdf", "application/pdf", sample_pdf())
    assert signed.pages == plain.pages and not signed.sections
    assert signed.notes == ["Documento firmato digitalmente: firma non verificata"]


def test_a_file_nested_past_the_limit_is_named_not_read(converter: None) -> None:
    data = sample_pdf()
    for level in range(formats.MAX_DEPTH + 1):
        data = fx.build_zip({f"livello{level}.{'pdf' if level == 0 else 'zip'}": data})
    out = fascicolo.extract("fascicolo.zip", "application/zip", data)
    assert any(f"file annidato oltre {formats.MAX_DEPTH} livelli" in note for note in out.notes)
    assert PDF_TEXT not in "\n".join(out.pages) and not out.content_complete


def test_scanned_pages_inside_a_mail_are_never_left_to_the_background(monkeypatch: pytest.MonkeyPatch) -> None:
    """The background OCR reopens the original the lawyer gave: inside a mail it is not the PDF, so the pages the
    deadline left are said to be unread, with what to do, and the queue never takes them."""
    def scanned(source: bytes | Path) -> Extracted:
        return Extracted(["", ""], quality=[{"page": n, "method": "ocr", "status": "unread"} for n in (1, 2)],
                         notes=[f"{OCR_PENDING}: 2 pagine scansionate ancora da leggere"])

    monkeypatch.setattr(fascicolo, "_pdf", scanned)
    alone = fascicolo.extract("scansione.pdf", "application/pdf", sample_pdf())
    assert _ocr_left({"coverage": alone.coverage()}) == [1, 2]
    message = fx.eml(nested=False)
    for out in (fascicolo.extract("pec.eml", "message/rfc822", message),
                fascicolo.extract("scansione.pdf.p7m", "application/pkcs7-mime", fx.p7m(sample_pdf()))):
        assert _ocr_left({"coverage": out.coverage()}) == []
        assert not any(OCR_PENDING in note for note in out.notes)
        assert any("2 pagine scansionate non lette nel tempo dell'OCR" in note for note in out.notes)


def test_a_file_on_disk_is_told_by_its_content_not_its_name(tmp_path: Path, converter: None) -> None:
    archive = tmp_path / "atti.pdf"
    archive.write_bytes(fx.build_zip({"memoria.pdf": sample_pdf()}))
    out = fascicolo.extract_file("atti.pdf", "application/pdf", archive)
    assert out.sections and any(page.startswith("— allegato: memoria.pdf —") for page in out.pages)
    damaged = tmp_path / "rotto.pdf"
    damaged.write_bytes(bytes(range(32)) * 8)  # nothing a reader knows: the name says PDF, so the lawyer hears it is damaged
    assert fascicolo.extract_file("rotto.pdf", "application/pdf", damaged).notes == ["PDF danneggiato o non leggibile"]
