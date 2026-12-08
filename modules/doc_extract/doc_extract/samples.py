"""Files built in code, byte by byte, for testing the readers: every sample is a real file in the format it names, so
a test reads what a word processor, a spreadsheet or a mail program would have written, and a guard is tried on what
an attacker would send. The sample texts are Italian, and the tests read them with the ITALIAN locale: accents, the
decimal comma and the day-first date are exercised by every one of them."""

from __future__ import annotations

__all__ = ["CSV", "FATTURA", "HTML", "LZFU", "LZFU_DICTIONARY", "MELA", "OID_DATA", "PAGE_BOX", "PDF", "PNG", "RTF",
           "W_NS", "Box", "Storage", "build_zip", "cfb", "der", "docx", "eml", "fake_soffice", "filetime", "heic_photo", "lzfu", "msg",
           "odf", "odp", "ods", "odt", "p7m", "patch_directory", "pdf", "pptx", "repack", "strict", "tsd",
           "uncompressed_rtf", "xlsx"]

import base64
import io
import os
import stat
import struct
import sys
import zipfile
from email.message import EmailMessage
from pathlib import Path

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63f8cfc0f01f0005000101"
                    "a2a5dcdc0000000049454e44ae426082")
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"')


def build_zip(files: dict[str, str | bytes], stored: tuple[str, ...] = ()) -> bytes:
    """A ZIP of these files, in this order; the names in `stored` are not compressed."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(zipfile.ZipInfo(name, (2024, 1, 2, 3, 4, 6)), content,
                             zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED)
    return out.getvalue()


def repack(data: bytes, changes: dict[str, str | bytes | None]) -> bytes:
    """The ZIP with these entries replaced, added (a new one goes last) or, given None, removed; the others as they
    were, the stored ones still stored."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files: dict[str, str | bytes | None] = {name: archive.read(name) for name in archive.namelist()}
        stored = tuple(info.filename for info in archive.infolist() if info.compress_type == zipfile.ZIP_STORED)
    files.update(changes)
    return build_zip({name: content for name, content in files.items() if content is not None}, stored=stored)


def patch_directory(data: bytes, name: str, *, flags: int | None = None, sizes: tuple[int, int] | None = None) -> bytes:
    """The ZIP with one entry's central-directory record changed: its flag bits, or (compressed, uncompressed) sizes.
    What a hostile archive says about itself is exactly what these let a test forge."""
    out = bytearray(data)
    at = out.find(b"PK\x01\x02")
    while at >= 0:
        length = struct.unpack_from("<H", out, at + 28)[0]
        if out[at + 46:at + 46 + length] == name.encode():
            if flags is not None:
                struct.pack_into("<H", out, at + 8, flags)
            if sizes is not None:
                struct.pack_into("<II", out, at + 20, *sizes)
            return bytes(out)
        at = out.find(b"PK\x01\x02", at + 4)
    raise KeyError(name)


# ---- OOXML ---------------------------------------------------------------------------------------------------------

def _rels(*targets: tuple[str, str, str]) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{_PKG}">' +
            "".join(f'<Relationship Id="{i}" Type="{_REL}/{kind}" Target="{target}"/>' for i, kind, target in targets) +
            "</Relationships>")


# The Transitional namespaces and the Strict ones they become, as the standard writes them (ISO 29500 part 1).
_STRICT = tuple((f"http://schemas.openxmlformats.org/{old}", f"http://purl.oclc.org/ooxml/{new}") for old, new in (
    ("wordprocessingml/2006/main", "wordprocessingml/main"), ("spreadsheetml/2006/main", "spreadsheetml/main"),
    ("presentationml/2006/main", "presentationml/main"), ("drawingml/2006/main", "drawingml/main"),
    ("drawingml/2006/diagram", "drawingml/diagram"), ("officeDocument/2006/relationships", "officeDocument/relationships")))


def strict(data: bytes) -> bytes:
    """An Office Open XML package saved as Strict: every XML part and relationship names its elements in the
    `purl.oclc.org/ooxml` namespaces, which the Transitional ones the builders write become."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        parts = {name: archive.read(name).decode("utf-8") for name in archive.namelist() if name.endswith((".xml", ".rels"))}
    for old, new in _STRICT:
        parts = {name: text.replace(old, new) for name, text in parts.items()}
    return repack(data, dict(parts))


def xlsx(*, first: str | None = None) -> bytes:
    """Two visible sheets and a hidden one: shared and inline strings, a date, an amount, a boolean, a gap."""
    sheet = (f'<worksheet xmlns="{_MAIN}"><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
             '<row r="2"><c r="A2" s="1"><v>45292</v></c><c r="B2" s="2"><v>1234.5</v></c>'
             '<c r="C2" t="inlineStr"><is><t>Acconto</t></is></c></row>'
             '<row r="3"><c r="A3"><v>7</v></c><c r="C3" t="s"><v>3</v></c><c r="D3"/></row>'
             '<row r="5"><c r="A5" t="b"><v>1</v></c><c r="C5" s="3"><v>0.25</v></c></row>'
             '</sheetData></worksheet>')
    second = (f'<worksheet xmlns="{_MAIN}"><sheetData><row r="1"><c r="A1" t="str"><f>A1</f><v>Parte</v></c>'
              f'<c r="B1" t="inlineStr"><is><t>Mario Rossi</t></is></c></row></sheetData></worksheet>')
    return build_zip({
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "_rels/.rels": _rels(("rId1", "officeDocument", "xl/workbook.xml")),
        "xl/workbook.xml": (f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets><sheet name="Spese" sheetId="1" r:id="rId1"/>'
                            '<sheet name="Parti" sheetId="2" r:id="rId2"/>'
                            '<sheet name="Bozza" sheetId="3" state="hidden" r:id="rId3"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": _rels(("rId1", "worksheet", "worksheets/sheet1.xml"),
                                            ("rId2", "worksheet", "worksheets/sheet2.xml"),
                                            ("rId3", "worksheet", "worksheets/sheet3.xml"),
                                            ("rId4", "sharedStrings", "sharedStrings.xml"), ("rId5", "styles", "styles.xml")),
        "xl/sharedStrings.xml": (f'<sst xmlns="{_MAIN}"><si><t>Data</t></si><si><t>Importo</t></si><si><t>Causale</t></si>'
                                 '<si><r><t>Rossi </t></r><r><t>&amp; Bianchi</t></r></si></sst>'),
        "xl/styles.xml": (f'<styleSheet xmlns="{_MAIN}"><numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00\\ &quot;€&quot;"/>'
                          '</numFmts><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/>'
                          '<xf numFmtId="9"/></cellXfs></styleSheet>'),
        "xl/worksheets/sheet1.xml": first if first is not None else sheet,
        "xl/worksheets/sheet2.xml": second,
        "xl/worksheets/sheet3.xml": f'<worksheet xmlns="{_MAIN}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>segreto</t></is></c></row></sheetData></worksheet>',
    })


def docx(body: str, *extra: tuple[str, str | bytes], prolog: str = "", numbering: str = "", styles: str = "") -> bytes:
    """A Word file of this body XML (prefix `w:`), with these numbering and styles definitions when given."""
    parts = {"word/numbering.xml": f"<w:numbering {W_NS}>{numbering}</w:numbering>" if numbering else "",
             "word/styles.xml": f"<w:styles {W_NS}>{styles}</w:styles>" if styles else ""}
    return build_zip({"[Content_Types].xml": "<Types/>",
                      "word/document.xml": f"{prolog}<w:document {W_NS}><w:body>{body}</w:body></w:document>",
                      **{name: xml for name, xml in parts.items() if xml}, **dict(extra)})


def pptx(*, hidden: tuple[int, ...] = (), footer: str = "") -> bytes:
    """Two slides listed in the opposite order to their files, the second with a speaker note. `hidden` names the slide
    files the show skips (1: slide1.xml), `footer` is the text of a footer placeholder on each slide."""
    ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
          f'xmlns:r="{_REL}"')
    holder = (f'<p:sp><p:nvSpPr><p:cNvPr id="9" name="Footer"/><p:cNvSpPr/><p:nvPr><p:ph type="ftr"/></p:nvPr></p:nvSpPr><p:txBody>'
              f'<a:p><a:r><a:t>{footer}</a:t></a:r></a:p></p:txBody></p:sp>') if footer else ""

    def slide(number: int, *paragraphs: str) -> str:
        body = "".join(f"<a:p><a:r><a:t>{p}</a:t></a:r></a:p>" for p in paragraphs)
        show = ' show="0"' if number in hidden else ""
        return (f"<p:sld {ns}{show}><p:cSld><p:spTree><p:sp><p:txBody>{body}</p:txBody></p:sp>{holder}</p:spTree></p:cSld>"
                "</p:sld>")

    note = (f"<p:notes {ns}><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Ricordare la prescrizione</a:t></a:r></a:p>"
            "</p:txBody></p:sp></p:spTree></p:cSld></p:notes>")
    return build_zip({
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "ppt/presentation.xml": (f"<p:presentation {ns}><p:sldIdLst><p:sldId id=\"256\" r:id=\"rId2\"/>"
                                 "<p:sldId id=\"257\" r:id=\"rId1\"/></p:sldIdLst></p:presentation>"),
        "ppt/_rels/presentation.xml.rels": _rels(("rId1", "slide", "slides/slide1.xml"), ("rId2", "slide", "slides/slide2.xml")),
        "ppt/slides/slide1.xml": slide(1, "Conclusioni", "Si chiede il rigetto"),
        "ppt/slides/slide2.xml": slide(2, "Fatti di causa", "Notifica del 3 marzo"),
        "ppt/slides/_rels/slide2.xml.rels": _rels(("rId1", "notesSlide", "../notesSlides/notesSlide1.xml")),
        "ppt/notesSlides/notesSlide1.xml": note,
    })


# ---- OpenDocument --------------------------------------------------------------------------------------------------

_ODF_NS = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
           'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
           'xmlns:presentation="urn:oasis:names:tc:opendocument:xmlns:presentation:1.0" '
           'xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"')


def odf(mime: str, body: str, styles: str = "", master: str = "") -> bytes:
    """An OpenDocument file: the `mimetype` entry first and stored, as the standard asks, a manifest and a content.xml
    with these automatic styles; with `master` (master pages, the headers and footers) a styles.xml that holds it."""
    media = f"application/vnd.oasis.opendocument.{mime}"
    layout_entry = '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>' if master else ""
    manifest = ('<?xml version="1.0"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                f'manifest:version="1.2"><manifest:file-entry manifest:full-path="/" manifest:media-type="{media}"/>'
                f'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>{layout_entry}'
                "</manifest:manifest>")
    content = (f'<?xml version="1.0"?><office:document-content {_ODF_NS} office:version="1.2">'
               f'<office:automatic-styles>{styles}</office:automatic-styles><office:body>{body}'
               '</office:body></office:document-content>')
    layout = (f'<?xml version="1.0"?><office:document-styles {_ODF_NS} office:version="1.2"><office:master-styles>{master}'
              "</office:master-styles></office:document-styles>") if master else ""
    return build_zip({"mimetype": media, "META-INF/manifest.xml": manifest, "content.xml": content,
                      **({"styles.xml": layout} if layout else {})}, stored=("mimetype",))


def odt() -> bytes:
    return odf("text", '<office:text><text:h>Atto di citazione</text:h><text:p>Il<text:s/>sig. Rossi<text:tab/>cita<text:line-break/>'
                       'il sig. Bianchi<text:note><text:note-body><text:p>Art. 2043 c.c.</text:p></text:note-body></text:note>.</text:p>'
                       '<table:table><table:table-row><table:table-cell><text:p>Voce</text:p></table:table-cell>'
                       '<table:table-cell><text:p>Euro</text:p></table:table-cell></table:table-row></table:table>'
                       '<text:p>Fine</text:p></office:text>')


def ods(repeat: int = 3, *, trailing: bool = True) -> bytes:
    """One sheet: a header, a row repeated `repeat` times and, as an office program leaves them, a million empty rows."""
    empty = ('<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/>'
             "</table:table-row>") if trailing else ""
    return odf("spreadsheet", '<office:spreadsheet><table:table table:name="Spese">'
                              '<table:table-row><table:table-cell office:value-type="string"><text:p>Voce</text:p></table:table-cell>'
                              '<table:table-cell office:value-type="string"><text:p>Totale</text:p></table:table-cell></table:table-row>'
                              f'<table:table-row table:number-rows-repeated="{repeat}"><table:table-cell office:value-type="string">'
                              '<text:p>Bollo</text:p></table:table-cell><table:table-cell office:value-type="float" office:value="16">'
                              f'<text:p>16,00</text:p></table:table-cell></table:table-row>{empty}</table:table></office:spreadsheet>')


def odp() -> bytes:
    return odf("presentation", '<office:presentation><draw:page draw:name="page1"><draw:frame><draw:text-box><text:p>Apertura</text:p>'
                               '</draw:text-box></draw:frame><presentation:notes><draw:frame><draw:text-box><text:p>Salutare</text:p>'
                               '</draw:text-box></draw:frame></presentation:notes></draw:page>'
                               '<draw:page draw:name="page2"><draw:frame><draw:text-box><text:p>Chiusura</text:p></draw:text-box>'
                               '</draw:frame></draw:page></office:presentation>')


# ---- mail, text ----------------------------------------------------------------------------------------------------

def eml(*, nested: bool = True, attach: bool = True) -> bytes:
    """A mail with an accented subject, a PDF attached and a forwarded message."""
    mail = EmailMessage()
    mail["From"] = "Avv. Anna Verdi <anna@studio.example>"
    mail["To"] = "collega@studio.example, Mario Rossi <mario@cliente.example>"
    mail["Cc"] = "segreteria@studio.example"
    mail["Date"] = "Tue, 05 Mar 2024 10:30:00 +0100"
    mail["Subject"] = "Perizia è pronta"
    mail.set_content("Buongiorno,\nin allegato la perizia.\n")
    if attach:
        mail.add_attachment(PDF, maintype="application", subtype="pdf", filename="perizia.pdf")
    if nested:
        inner = EmailMessage()
        inner["From"] = "giudice@tribunale.example"
        inner["Subject"] = "Rinvio udienza"
        inner.set_content("L'udienza è rinviata.\n")
        mail.add_attachment(inner)
    return mail.as_bytes()


RTF = (rb"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0 Arial;}}{\colortbl;\red0\green0\blue0;}\f0\fs24 Caro Collega,\par "
       rb"il giudice ha rinviato l\'91udienza. Perch\'e9 @u8364? 100\tab @u-10179?@u-8704?\par "
       rb"{\*\generator Msftedit;}{\info{\author Nascosto}}Fine\par}").replace(b"@u", bytes([92]) + b"u")  # "@u" is a \u escape

HTML = (b"<!DOCTYPE html><html><head><title>Titolo</title><style>p{color:red}</style><script>var x = '<p>no</p>';</script>"
        b"</head><body><h1>Atto</h1><p>Primo &amp; secondo &egrave; <b>qui</b></p><ul><li>uno</li><li>due</li></ul>"
        b"<table><tr><td>A</td><td>B</td></tr></table><!-- nascosto --></body></html>")

FATTURA = """<?xml version="1.0" encoding="UTF-8"?>
<p:FatturaElettronica versione="FPR12" xmlns:p="http://ivaservizi.agenziaentrate.gov.it/docs/xsd/fatture/v1.2">
 <FatturaElettronicaHeader>
  <CedentePrestatore><DatiAnagrafici><IdFiscaleIVA><IdPaese>IT</IdPaese><IdCodice>01234567890</IdCodice></IdFiscaleIVA>
   <Anagrafica><Denominazione>Studio Legale Verdi</Denominazione></Anagrafica></DatiAnagrafici>
   <Sede><Indirizzo>Via Roma</Indirizzo><NumeroCivico>1</NumeroCivico><CAP>00100</CAP><Comune>Roma</Comune><Provincia>RM</Provincia></Sede>
  </CedentePrestatore>
  <CessionarioCommittente><DatiAnagrafici><CodiceFiscale>RSSMRA80A01H501U</CodiceFiscale>
   <Anagrafica><Nome>Mario</Nome><Cognome>Rossi</Cognome></Anagrafica></DatiAnagrafici></CessionarioCommittente>
 </FatturaElettronicaHeader>
 <FatturaElettronicaBody>
  <DatiGenerali><DatiGeneraliDocumento><TipoDocumento>TD06</TipoDocumento><Divisa>EUR</Divisa><Data>2024-03-05</Data>
   <Numero>12/A</Numero><ImportoTotaleDocumento>1464.00</ImportoTotaleDocumento><Causale>Assistenza causa RG 123/2023</Causale>
  </DatiGeneraliDocumento></DatiGenerali>
  <DatiBeniServizi>
   <DettaglioLinee><NumeroLinea>1</NumeroLinea><Descrizione>Onorario</Descrizione><Quantita>1.00000000</Quantita>
    <PrezzoUnitario>1200.00000000</PrezzoUnitario><PrezzoTotale>1200.00000000</PrezzoTotale><AliquotaIVA>22.00</AliquotaIVA>
   </DettaglioLinee>
   <DatiRiepilogo><AliquotaIVA>22.00</AliquotaIVA><ImponibileImporto>1200.00</ImponibileImporto><Imposta>264.00</Imposta></DatiRiepilogo>
  </DatiBeniServizi>
  <DatiPagamento><CondizioniPagamento>TP02</CondizioniPagamento><DettaglioPagamento><ModalitaPagamento>MP05</ModalitaPagamento>
   <DataScadenzaPagamento>2024-04-04</DataScadenzaPagamento><ImportoPagamento>1464.00</ImportoPagamento>
   <IBAN>IT60X0542811101000000123456</IBAN></DettaglioPagamento></DatiPagamento>
  <Allegati><NomeAttachment>parcella</NomeAttachment><FormatoAttachment>PDF</FormatoAttachment><Attachment>{pdf}</Attachment></Allegati>
 </FatturaElettronicaBody>
</p:FatturaElettronica>
""".replace("{pdf}", base64.b64encode(PDF).decode())

CSV = "Data;Descrizione;Importo\n05/03/2024;Perché è così;1.234,50\n06/03/2024;Città;99,00\n".encode("cp1252")


# ---- DER (CMS and time-stamped data) --------------------------------------------------------------------------------

def der(tag: int, content: bytes) -> bytes:
    """One DER element: tag, definite length, content."""
    size = len(content)
    head = bytes([size]) if size < 0x80 else bytes([0x80 | (size.bit_length() + 7) // 8]) + size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag]) + head + content


OID_DATA = bytes.fromhex("2a864886f70d010701")


def p7m(content: bytes, *, chunked: bool = False, indefinite: bool = False) -> bytes:
    """A CAdES envelope around `content`: ContentInfo { signedData { version, digests, encapContentInfo } }, signature
    left out, which is what the readers do not look at. `chunked` cuts the content into constructed OCTET STRING pieces."""
    if chunked:
        half = len(content) // 2
        octets = der(0x24, der(4, content[:half]) + der(4, content[half:]))
    else:
        octets = der(4, content)
    encapsulated = der(0x30, der(6, OID_DATA) + der(0xA0, octets))
    signed_data = der(0x30, der(2, b"\x01") + der(0x31, b"") + encapsulated + der(0x31, b""))
    body = der(6, bytes.fromhex("2a864886f70d010702")) + der(0xA0, signed_data)
    if indefinite:
        return b"\x30\x80" + body + b"\x00\x00"
    return der(0x30, body)


def tsd(content: bytes, name: str = "contratto.pdf") -> bytes:
    """RFC 5544 TimeStampedData: version, a dataUri, the content, and the (here empty) temporal evidence."""
    body = der(2, b"\x01") + der(0x16, name.encode()) + der(4, content) + der(0x30, b"")
    return der(0x30, der(6, bytes.fromhex("2a864886f70d010910011f")) + der(0xA0, der(0x30, body)))


# ---- Outlook .msg (a compound file) --------------------------------------------------------------------------------

_END, _FREE, _FAT_SECTOR, _NONE = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD, 0xFFFFFFFF
Storage = dict[str, "bytes | Storage"]


def _entry(name: str, kind: int, left: int, right: int, child: int, start: int, size: int) -> bytes:
    raw = name.encode("utf-16-le")
    return struct.pack("<64sHBBIII16sIQQIQ", raw.ljust(64, b"\0"), len(raw) + 2 if name else 0, kind, 1, left, right, child,
                       bytes(16), 0, 0, 0, start, size)


def cfb(root: Storage) -> bytes:
    """A compound file (the container of .msg, .doc, .xls, .ppt): a directory tree, a mini stream for what is under
    4096 bytes, a FAT. Siblings are chained as right children, which a reader that walks the tree accepts."""
    entries: list[list] = [["Root Entry", 5, _NONE, _NONE, _NONE, b""]]  # name, kind, left, right, child, data
    pending = [(0, root)]
    while pending:
        parent, tree = pending.pop(0)
        first = len(entries)
        for number, (name, value) in enumerate(tree.items()):
            entries.append([name, 1 if isinstance(value, dict) else 2, _NONE, first + number + 1 if number < len(tree) - 1 else _NONE,
                            _NONE, value if isinstance(value, bytes) else b""])
            if isinstance(value, dict):
                pending.append((first + number, value))
        if tree:
            entries[parent][4] = first
    return _assemble(entries)


def _assemble(entries: list[list]) -> bytes:
    mini = bytearray()
    mini_fat: list[int] = []
    big: list[bytes] = []
    placed: list[tuple[int, int]] = []  # (start, size) per entry; start is a mini sector or a big-stream number
    for _, kind, _, _, _, data in entries:
        if kind != 2 or not data:
            placed.append((_END, 0))
        elif len(data) < 4096:
            placed.append((len(mini) // 64, len(data)))
            count = -(-len(data) // 64)
            mini_fat += list(range(len(mini) // 64 + 1, len(mini) // 64 + count)) + [_END]
            mini += data.ljust(count * 64, b"\0")
        else:
            placed.append((len(big), len(data)))
            big.append(data)
    directory_sectors = -(-len(entries) // 4)
    mini_fat_sectors = -(-len(mini_fat) // 128)
    mini_stream_sectors = -(-len(mini) // 512)
    big_sectors = [-(-len(d) // 512) for d in big]
    fixed = directory_sectors + mini_fat_sectors + mini_stream_sectors + sum(big_sectors)
    fat_sectors = 1
    while fat_sectors * 128 < fixed + fat_sectors:
        fat_sectors += 1
    fat = [_FREE] * (fat_sectors * 128)
    cursor = 0

    def chain(count: int) -> int:
        nonlocal cursor
        first = cursor
        for i in range(count):
            fat[cursor + i] = cursor + i + 1 if i < count - 1 else _END
        cursor += count
        return first if count else _END

    first_directory = chain(directory_sectors)
    first_mini_fat = chain(mini_fat_sectors)
    first_mini_stream = chain(mini_stream_sectors)
    firsts = [chain(n) for n in big_sectors]
    difat = list(range(cursor, cursor + fat_sectors))
    for sector in difat:
        fat[sector] = _FAT_SECTOR
    cursor += fat_sectors
    header = struct.pack("<8s16sHHHHH6xIIIIIIIII", bytes.fromhex("d0cf11e0a1b11ae1"), bytes(16), 0x3E, 3, 0xFFFE, 9, 6, 0,
                         fat_sectors, first_directory, 0, 4096, first_mini_fat if mini_fat else _END, mini_fat_sectors, _END, 0)
    header += struct.pack("<109I", *difat, *([_FREE] * (109 - len(difat))))
    rows = []
    for number, (name, kind, left, right, child, data) in enumerate(entries):
        start, size = placed[number]
        if number == 0:
            start, size = (first_mini_stream if mini else _END), len(mini)
        elif kind == 2 and len(data) >= 4096:
            start = firsts[start]
        rows.append(_entry(name, kind, left, right, child, start, size))
    rows += [_entry("", 0, _NONE, _NONE, _NONE, 0, 0)] * (directory_sectors * 4 - len(rows))
    out = bytearray(header)
    out += b"".join(rows)
    out += struct.pack(f"<{mini_fat_sectors * 128}I", *mini_fat, *([_FREE] * (mini_fat_sectors * 128 - len(mini_fat))))
    out += bytes(mini).ljust(mini_stream_sectors * 512, b"\0")
    for data in big:
        out += data.ljust(-(-len(data) // 512) * 512, b"\0")
    out += struct.pack(f"<{len(fat)}I", *fat)
    return bytes(out)


def _unicode(pid: str, text: str) -> tuple[str, bytes]:
    return f"__substg1.0_{pid}001F", text.encode("utf-16-le")


def _properties(header: int, *props: tuple[int, int, bytes]) -> bytes:
    """A message's property stream: a header of 32 bytes (24 for a message inside a message, 8 for a recipient or an
    attachment), then 16 bytes for each fixed-size property (type, id, flags, value)."""
    return bytes(header) + b"".join(struct.pack("<HHI8s", kind, pid, 6, value.ljust(8, b"\0")) for kind, pid, value in props)


def filetime(year: int, month: int, day: int, hour: int, minute: int) -> bytes:
    import datetime
    delta = datetime.datetime(year, month, day, hour, minute, tzinfo=datetime.UTC) - datetime.datetime(1601, 1, 1, tzinfo=datetime.UTC)
    return struct.pack("<Q", (delta.days * 86400 + delta.seconds) * 10_000_000)


def msg(*, body: str = "Buongiorno,\r\nin allegato l'atto.", inner: bool = True, body_streams: dict[str, bytes] | None = None,
        ole: bool = False) -> bytes:
    """An Outlook message: sender, one To and one Cc recipient, a date, a PDF attached and a message attached (kept as
    a message, PR_ATTACH_METHOD 5); with `ole`, a spreadsheet embedded as an OLE object (method 6) as well."""
    streams: Storage = dict([
        ("__properties_version1.0", _properties(32, (0x40, 0x0039, filetime(2024, 3, 5, 9, 30)))),
        _unicode("0037", "Atto di citazione"), _unicode("0C1A", "Anna Verdi"), _unicode("5D01", "anna@studio.example"),
        ("__recip_version1.0_#00000000", {"__properties_version1.0": _properties(8, (3, 0x0C15, struct.pack("<I", 1))),
                                          **dict([_unicode("3001", "Mario Rossi"), _unicode("39FE", "mario@cliente.example")])}),
        ("__recip_version1.0_#00000001", {"__properties_version1.0": _properties(8, (3, 0x0C15, struct.pack("<I", 2))),
                                          **dict([_unicode("3001", "Segreteria"), _unicode("39FE", "segreteria@studio.example")])}),
        ("__attach_version1.0_#00000000", {"__properties_version1.0": _properties(8), **dict([_unicode("3707", "atto.pdf")]),
                                           "__substg1.0_37010102": PDF}),
    ])
    if body_streams is None:
        streams.update([_unicode("1000", body)])
    else:
        streams.update(body_streams)
    if inner:
        streams["__attach_version1.0_#00000001"] = {
            "__properties_version1.0": _properties(8, (3, 0x3705, struct.pack("<I", 5))), **dict([_unicode("3707", "Inoltro.msg")]),
            "__substg1.0_3701000D": {"__properties_version1.0": _properties(24), **dict([_unicode("0037", "Rinvio"),
                                                                                         _unicode("1000", "Rinviata al 9 maggio.")])}}
    if ole:
        streams["__attach_version1.0_#00000002"] = {
            "__properties_version1.0": _properties(8, (3, 0x3705, struct.pack("<I", 6))), **dict([_unicode("3707", "Spese.xls")]),
            "__substg1.0_3701000D": {"CONTENTS": bytes(64)}}
    return cfb(streams)


# The 207 bytes a compressed-RTF window starts with (MS-OXRTFCP 2.1.3.1.1), typed here from the specification and not
# imported from the reader, so a test of the reader does not trust the reader's copy.
LZFU_DICTIONARY = (rb"{\rtf1\ansi\mac\deff0\deftab720{\fonttbl;}{\f0\fnil \froman \fswiss \fmodern \fscript \fdecor MS Sans Serif"
                   rb"Symbol" rb"Arial" rb"Times New Roman" rb"Courier{\colortbl\red0\green0\blue0" + b"\r\n" +
                   rb"\par \pard\plain\f0\fs20\b\i\u\tab\tx")
LZFU = 0x75465A4C
MELA = 0x414C454D  # "MELA": the same header over RTF that was not compressed


def lzfu(rtf: bytes) -> bytes:
    """Compressed RTF as an encoder writes it: a window that starts with the dictionary above; a copy is (offset in the
    window, length 2 to 17) and goes through the window as it is written; a copy whose offset is the write position ends
    the stream. The checksum field is left 0, which the reader does not use."""
    window = bytearray(LZFU_DICTIONARY.ljust(4096, b" "))
    write = len(LZFU_DICTIONARY)
    tokens: list[bytes | tuple[int, int]] = []
    i = 0
    while i < len(rtf):
        best = (0, 0)
        at = window.find(rtf[i:i + 3])
        while at >= 0 and len(rtf) - i >= 3:
            n = 0
            while n < 17 and i + n < len(rtf) and at + n < 4096 and window[at + n] == rtf[i + n]:
                n += 1
            overlaps = any((at + k - write) % 4096 < n for k in range(n))
            if n > best[1] and not overlaps:
                best = (at, n)
            at = window.find(rtf[i:i + 3], at + 1)
        if best[1] >= 3:
            tokens.append(best)
            length = best[1]
            copied = bytes(window[(best[0] + k) % 4096] for k in range(length))
        else:
            tokens.append(rtf[i:i + 1])
            length, copied = 1, rtf[i:i + 1]
        for k, byte in enumerate(copied):
            window[(write + k) % 4096] = byte
        write = (write + length) % 4096
        i += length
    tokens.append((write, 2))
    body = bytearray()
    for start in range(0, len(tokens), 8):
        group = tokens[start:start + 8]
        body.append(sum(1 << bit for bit, token in enumerate(group) if isinstance(token, tuple)))
        for token in group:
            body += struct.pack(">H", token[0] << 4 | token[1] - 2) if isinstance(token, tuple) else token
    return struct.pack("<4I", len(body) + 12, len(rtf), LZFU, 0) + bytes(body)


def uncompressed_rtf(rtf: bytes) -> bytes:
    return struct.pack("<4I", len(rtf) + 12, len(rtf), MELA, 0) + rtf


def heic_photo() -> bytes:
    """A small red HEIC photo, as a phone saves one; needs pillow-heif."""
    import pillow_heif
    from PIL import Image

    out = io.BytesIO()
    pillow_heif.from_pillow(Image.new("RGB", (64, 48), (200, 30, 30))).save(out, quality=50)
    return out.getvalue()


def _shown(line: str, mark: int) -> bytes:
    """One line for a content stream: what stands between two ^ is a footnote mark, set at `mark` points and raised 4."""
    parts = [part.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
             for part in line.split("^")]
    return b"".join(b"/F1 %d Tf 4 Ts (%s) Tj /F1 11 Tf 0 Ts " % (mark, part) if n % 2 else b"(%s) Tj " % part
                    for n, part in enumerate(parts) if part) + b"T* "


Box = tuple[float, float, float, float]  # left, bottom, width, height of a picture, in points on an A4 page (595 x 842)
PAGE_BOX: Box = (0, 0, 595, 842)  # a picture the size of the page: a scan's


def pdf(*texts: str, encrypted: bool = False, invisible: bool = False, mark: int = 7,
        images: dict[int, list[Box]] | None = None, framed: tuple[float, ...] | None = None) -> bytes:
    """A PDF with one A4 page per text, set in Helvetica (WinAnsi, so accents are kept), one line per text line; an
    empty text is a page without a text layer, as a scan's. A footnote mark is written between carets
    ("1.250,00^1^"), set at `mark` points against the text's 11. `encrypted` declares a password a reader is asked
    for; `invisible` draws the text in render mode 3, as a scanner lays its own OCR under the picture of a page.
    `images` puts pictures on pages (page index -> boxes: `PAGE_BOX` is a scan's, a small one a logo), drawn under
    the text as a scanner or a letterhead does; `framed` (a matrix a b c d e f) draws them inside a form that the
    page places with that matrix, as a program that stamps a page it did not make does."""
    drawn = {i: b"".join(b"q %g 0 0 %g %g %g cm /Im1 Do Q\n" % (width, height, left, bottom)
                         for left, bottom, width, height in boxes)
             for i, boxes in (images or {}).items() if boxes}
    picture = 4 + 2 * len(texts)  # the one raster every picture is, after the pages; the forms follow it
    forms = {i: picture + 1 + k for k, i in enumerate(sorted(drawn))} if framed else {}
    objects = [b"<</Type/Catalog/Pages 2 0 R>>",
               b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(len(texts))),
                                                        len(texts)),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    for i, text in enumerate(texts):
        lines = text.split("\n") if text else []
        if i in forms:
            under = b"q %g %g %g %g %g %g cm /Fm1 Do Q\n" % tuple(framed or ())
            names = b"/XObject<</Fm1 %d 0 R>>" % forms[i]
        elif i in drawn:
            under, names = drawn[i], b"/XObject<</Im1 %d 0 R>>" % picture
        else:
            under, names = b"", b""
        stream = (under + b"BT %s/F1 11 Tf 14 TL 56 780 Td " % (b"3 Tr " if invisible else b"")
                  + b"".join(_shown(line, mark) for line in lines) + b"ET")
        objects.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R>>%s>>"
                       b"/Contents %d 0 R>>" % (names, 5 + 2 * i))
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream))
    if drawn:
        raster = bytes(20 + 200 * ((x // 2 + y // 2) % 2) for y in range(8) for x in range(8))  # a checkerboard
        objects.append(b"<</Type/XObject/Subtype/Image/Width 8/Height 8/ColorSpace/DeviceGray/BitsPerComponent 8"
                       b"/Length %d>>stream\n%s\nendstream" % (len(raster), raster))
        for i in forms:
            objects.append(b"<</Type/XObject/Subtype/Form/BBox[0 0 595 842]/Resources<</XObject<</Im1 %d 0 R>>>>"
                           b"/Length %d>>stream\n%s\nendstream" % (picture, len(drawn[i]), drawn[i]))
    extra = b""
    if encrypted:  # an owner and a user key no empty password opens: PDFium asks for the password
        objects.append(b"<</Filter/Standard/V 1/R 2/O<%s>/U<%s>/P -44>>" % (b"ab" * 32, b"cd" * 32))
        extra = b"/Encrypt %d 0 R/ID[<%s><%s>]" % (len(objects), b"01" * 16, b"01" * 16)
    out = io.BytesIO(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    out.seek(0, io.SEEK_END)
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (number, body))
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % offset for offset in offsets))
    out.write(b"trailer\n<</Size %d/Root 1 0 R%s>>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, extra, start))
    return out.getvalue()


def fake_soffice(folder: Path, script: str) -> str:
    """A launcher that runs this Python script as if it were LibreOffice: a .cmd on Windows, a shell script elsewhere."""
    body = folder / "fake_soffice.py"
    body.write_text(script, encoding="utf-8")
    if os.name == "nt":
        launcher = folder / "soffice.cmd"
        launcher.write_text(f'@"{sys.executable}" "{body}" %*\r\n', encoding="ascii")
    else:
        launcher = folder / "soffice"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{body}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
    return str(launcher)
