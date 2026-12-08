"""What a hostile or a broken file costs, one release criterion each (rfc/096-101 and 110): the Word reader under the
guard of every other format, the byte limits, the boundary no exception crosses, the DTD refused as the parser sees
it, the names that show only what they say, the converter that follows no link, and the small corrections of the
review. A guard test has two halves, as in `test_formats`: the sample is refused with the real limit, and read once it
is raised."""

import csv
import socketserver
import threading
from concurrent.futures import ThreadPoolExecutor
from email.message import EmailMessage
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from test_formats import FAST, MB, REAL, needs_soffice, pdf_text, read, read_as, refused, timed

from doc_extract import ITALIAN, LibreOffice, Limits, docx, formats, guard, libreoffice
from doc_extract import samples as fx

# ---- rfc/096: a Word file is opened as every other archive is, and its parts parsed within the same limits ------------


def empty_paragraphs(count: int, *, stored: bool = False) -> bytes:
    """A Word file of `count` empty paragraphs: a few bytes each, so many elements for its size."""
    body = f"<w:document {fx.W_NS}><w:body>".encode() + b"<w:p/>" * count + b"</w:body></w:document>"
    return fx.build_zip({"[Content_Types].xml": "<Types/>", "word/document.xml": body},
                        stored=("word/document.xml",) if stored else ())


def test_a_docx_with_more_elements_than_the_limit_is_refused_and_a_raised_limit_reads_it():
    many = empty_paragraphs(3000)
    refused(read_as("docx", "a.docx", many, limits=Limits(max_tree_elements=2000)), "XML con troppi elementi")
    out = read_as("docx", "a.docx", many, limits=Limits(max_tree_elements=5000))
    assert out.complete and out.notes == [ITALIAN.say("docx_sections")]


def test_fifty_megabytes_of_empty_elements_in_a_docx_are_refused_with_a_reason_and_never_built():
    huge = empty_paragraphs(9_000_000, stored=True)  # stored: the ratio guard has nothing to say, and 64 MB of XML is allowed
    assert 50 * MB < len(huge) < guard.LIMITS.max_xml_bytes
    out, seconds = timed("fondo.docx", huge)
    refused(out, "XML con troppi elementi")
    assert seconds < FAST  # a million elements are counted, not nine million built (11 s and 800 MB before)
    for call in (docx.read, docx.tables):
        with pytest.raises(guard.Refused, match="^xml_too_many_elements$"):
            call(huge)


def test_a_docx_nested_ten_thousand_levels_deep_is_refused_in_a_blink():
    deep = fx.docx("<w:sdt>" * 10_000 + "<w:p/>" + "</w:sdt>" * 10_000)
    out, seconds = timed("fondo.docx", deep)
    refused(out, "XML con annidamento eccessivo")
    assert seconds < FAST
    assert read_as("docx", "fondo.docx", deep, limits=Limits(max_xml_depth=20_000)).complete


def test_a_docx_with_a_hundred_thousand_entries_is_refused_before_one_is_listed():
    many = fx.build_zip({"word/document.xml": "<w:document/>", **{f"{i}.xml": "" for i in range(100_000)}})
    refused(read_as("docx", "tanti.docx", many), "archivio con troppi file")
    for call in (docx.read, docx.tables):
        with pytest.raises(guard.Refused, match="^zip_too_many_entries$"):
            call(many)


def test_a_docx_part_that_unpacks_a_thousand_times_larger_is_refused_by_ratio_and_a_raised_limit_reads_it():
    bomb = empty_paragraphs(200_000)
    assert len(bomb) < 20_000
    refused(read_as("docx", "bomba.docx", bomb), "archivio con compressione anomala (zip bomb)")
    assert read_as("docx", "bomba.docx", bomb, limits=Limits(max_zip_ratio=100_000)).complete


def test_a_damaged_docx_entry_is_damaged_and_goes_on_to_the_converter(monkeypatch):
    tried: list[str] = []
    monkeypatch.setattr(formats, "convert", lambda kind, *a: tried.append(kind) or formats.Read(notes=["via convertitore"]))
    whole = bytearray(fx.docx("<w:p><w:r><w:t>Atto</w:t></w:r></w:p>"))
    at = whole.find(b"<w:document") if b"<w:document" in whole else whole.find(b"PK\x03\x04", 40)
    whole[at + 40] ^= 0xFF  # inside the deflated body: the entry no longer inflates
    assert read_as("docx", "rotto.docx", bytes(whole)).notes == ["via convertitore"]
    assert tried == ["docx"]


# ---- rfc/097: the byte limits ----------------------------------------------------------------------------------------

def test_a_standalone_xml_over_the_byte_limit_is_refused_and_a_raised_limit_reads_it():
    wide = b'<?xml version="1.0"?><r>' + b"<e>x</e>" * 500 + b"</r>"
    refused(read_as("xml", "largo.xml", wide, limits=Limits(max_xml_bytes=1000)), "XML troppo grande")
    assert read_as("xml", "largo.xml", wide, limits=Limits(max_xml_bytes=10_000)).text.count("r/e: x") == 500
    refused(read_as("xml", "fattura.xml", fx.FATTURA.encode(), limits=Limits(max_xml_bytes=100)), "XML troppo grande")


def test_the_byte_limits_are_ordered_and_a_part_is_one_a_process_can_hold_twice():
    limits = guard.LIMITS
    assert limits.max_xml_bytes <= limits.max_zip_total <= limits.max_part_bytes  # an XML part, an archive's contents, a part
    assert limits.max_part_bytes == 256 * MB
    assert 2 * limits.max_part_bytes <= 512 * MB  # held whole, and again as text


# ---- rfc/098: nothing a hostile file does comes out of a reader as an exception ----------------------------------------

def boom(*_args):
    raise RecursionError("what a parser raises when a file asks for it")


def test_a_reader_that_raises_what_nobody_listed_gives_a_note_and_a_foreign_parser_says_damaged(monkeypatch):
    monkeypatch.setitem(formats._READERS, "txt", boom)
    out = read_as("txt", "a.txt", b"x")
    assert out.notes == ["File: file non leggibile"] and not out.complete and not out.text
    monkeypatch.setitem(formats._READERS, "msg", boom)
    assert read_as("msg", "a.msg", b"x").notes == ["MSG: file danneggiato o troppo grande"]
    monkeypatch.setitem(formats._READERS, "docx", boom)
    assert read_as("docx", "a.docx", b"x").notes == ["DOCX: file non leggibile"]


def test_a_content_nobody_could_name_is_not_a_kind_and_the_text_around_it_still_is(monkeypatch):
    monkeypatch.setattr(formats, "_binary", boom)
    assert formats.sniff("a.bin", bytes(100)) is None
    assert formats.sniff("a.txt", b"Un testo semplice\n") == "txt"


def test_an_ole_file_olefile_chokes_on_is_the_kind_its_name_says(monkeypatch):
    olefile = pytest.importorskip("olefile")

    def chokes(*_args):
        raise TypeError("what olefile raises on a directory it cannot walk")

    monkeypatch.setattr(olefile, "OleFileIO", chokes)
    forged = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(600)
    assert (formats.sniff("a.doc", forged), formats.sniff("a.xls", forged), formats.sniff("a.bin", forged)) == ("doc", "xls", None)


def test_a_forged_directory_entry_in_a_msg_is_a_note_and_never_an_exception():
    whole = bytearray(fx.msg())
    entry = bytes(whole).find("__properties_version1.0".encode("utf-16-le"))
    assert entry > 0
    for at in range(entry, entry + 128, 7):  # the name, its length and its type, as a hostile file sets them
        forged = bytearray(whole)
        forged[at] = 0
        out = read_as("msg", "a.msg", bytes(forged))
        assert isinstance(out.text, str)


@pytest.mark.parametrize(("header", "raw"), [
    ("mail_from", b"From: " + b"(" * 3000 + b")" * 3000 + b" anna@studio.example"),
    ("mail_to", b"To: " + b"a:" * 3000 + b";" * 3000),
])
def test_a_malformed_address_header_is_read_as_it_was_written_and_the_message_is_still_read(header, raw):
    out = read_as("eml", "a.eml", raw + b"\nSubject: Atto\n\ncorpo del messaggio")
    line = next(ln for ln in out.text.split("\n") if ln.startswith(ITALIAN.say(header)))
    assert line.removeprefix(ITALIAN.say(header) + ": ") == " ".join(raw.decode().split(": ", 1)[1].split())
    assert out.text.endswith("corpo del messaggio") and f"{ITALIAN.say('mail_subject')}: Atto" in out.text


def test_a_malformed_content_disposition_does_not_stop_the_message_being_read():
    raw = (b"From: a@studio.example\nContent-Type: multipart/mixed; boundary=x\n\n--x\n"
           b"Content-Disposition: attachment; filename=\"a\" " + b"(" * 3000 + b")" * 3000 + b"\n\ncorpo\n--x--\n")
    assert "corpo" in read_as("eml", "a.eml", raw).text


# ---- rfc/099: a DTD is what the parser says is one --------------------------------------------------------------------

ENTITIES = '<!DOCTYPE lolz [<!ENTITY a "AAAA"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">]><lolz>&b;</lolz>'
EIGHT_BIT = ["iso-8859-1", "iso-8859-15", "cp1252", "cp437", "koi8_r", "mac_roman", "us-ascii"]


@pytest.mark.parametrize("encoding", EIGHT_BIT)
def test_a_dtd_is_refused_in_each_8_bit_encoding_the_file_declares_and_expat_reads(encoding, monkeypatch):
    hostile = f'<?xml version="1.0" encoding="{encoding}"?>{ENTITIES}'.encode(encoding)
    refused(read_as("xml", "lolz.xml", hostile), "XML con DTD rifiutato")
    monkeypatch.setattr(guard, "refuse_dtd", lambda data: None)
    assert "AAAA" in read_as("xml", "lolz.xml", hostile).text  # the entity expands: only the guard stood in the way


@pytest.mark.parametrize("encoding", ["cp500", "cp037", "cp1026"])
def test_an_xml_in_ebcdic_is_not_xml_to_expat_and_is_read_as_text_without_expanding_anything(encoding):
    hostile = f'<?xml version="1.0" encoding="{encoding}"?>{ENTITIES}'.encode(encoding)
    out = read_as("xml", "lolz.xml", hostile)
    assert out.notes == ["XML non valido: letto come testo"] and "AAAA" not in out.text


@pytest.mark.parametrize("encoding", ["shift_jis", "gb2312", "big5", "euc_jp"])
def test_an_xml_declaring_a_multi_byte_encoding_is_invalid_xml_and_not_a_crash(encoding):
    data = f'<?xml version="1.0" encoding="{encoding}"?><a>x</a>'.encode(encoding)
    assert read_as("xml", "a.xml", data).notes == ["XML non valido: letto come testo"]
    assert read_as("xml", "a.xml", data[:30]).notes == ["XML non valido: letto come testo"]


@pytest.mark.parametrize("body", ["<!-- <!DOCTYPE x> --><r>testo</r>", "<r><![CDATA[<!DOCTYPE x>]]></r>"])
def test_the_word_doctype_in_a_comment_or_a_cdata_section_is_not_a_dtd(body):
    out = read_as("xml", "a.xml", f'<?xml version="1.0"?>{body}'.encode())
    assert "XML con DTD rifiutato" not in out.notes and out.complete


def test_a_dtd_after_a_prolog_of_comments_and_instructions_is_still_one():
    prolog = '<?xml version="1.0"?><!-- uno --><?stile x?><!-- due -->'
    refused(read_as("xml", "lolz.xml", (prolog + ENTITIES).encode()), "XML con DTD rifiutato")


# ---- rfc/100: a name shows what it says -------------------------------------------------------------------------------

# Built from code points, so that no source line of this file hides anything either.
RLO, ZWSP, BOM, SHY, LS, PS, NBSP, ACUTE, E_ACUTE = (chr(c) for c in (0x202E, 0x200B, 0xFEFF, 0xAD, 0x2028, 0x2029, 0xA0, 0x301, 0xE9))


@pytest.mark.parametrize(("name", "clean"), [
    (f"fattura{RLO}fdp.exe", "fatturafdp.exe"),  # the right-to-left override that makes "exe.pdf" out of "fdp.exe"
    (f"ate{ZWSP}stato{BOM}.pdf", "atestato.pdf"),  # zero-width characters
    (f"a{SHY}b.txt", "ab.txt"),  # a soft hyphen
    (f"a{LS}b{PS}c.txt", "abc.txt"),  # line and paragraph separators
    ("a\x85b\x9fc.txt", "abc.txt"),  # C1 controls
    ("a\x00b\x1f.txt", "ab.txt"),  # C0 controls and NUL
    (f"e{ACUTE}cole.pdf", f"{E_ACUTE}cole.pdf"),  # composed
    (f"a   b\t{NBSP}c.pdf", "a b c.pdf"),  # whitespace of every kind is one space
    (f"  ../a{RLO}/b  ", "a/b"),  # no directory climbing, whatever hides in it
    ("Фактура 请求 فاتورة.pdf", "Фактура 请求 فاتورة.pdf"),  # the letters of every script stay
])
def test_a_name_loses_what_does_not_show_is_composed_and_keeps_its_letters(name, clean):
    assert guard.clean_name(name, "senza-nome") == clean


def test_a_name_of_nothing_that_shows_is_the_fallback_and_a_long_one_keeps_its_end():
    assert guard.clean_name(f"{RLO}{ZWSP}{LS}", "senza-nome") == "senza-nome"
    assert guard.clean_name("x" * 500 + ".pdf", "n") == ("x" * 500 + ".pdf")[-guard.LIMITS.max_name_chars:]


def test_the_names_of_a_mail_attachment_and_a_zip_entry_are_cleaned_the_same_way():
    mail = EmailMessage()
    mail["From"] = "a@studio.example"
    mail.set_content("corpo")
    mail.add_attachment(fx.PDF, maintype="application", subtype="pdf", filename=f"fattura{RLO}fdp.exe")
    assert [n for n, _, _ in read("a.eml", mail.as_bytes()).parts] == ["fatturafdp.exe"]
    zipped = read("a.zip", fx.build_zip({f"dentro/ate{ZWSP}stato.pdf": fx.PDF}))
    assert [n for n, _, _ in zipped.parts] == ["dentro/atestato.pdf"]


# ---- rfc/110 ------------------------------------------------------------------------------------------------------

def test_a_title_line_before_one_long_paragraph_keeps_the_paragraph_up_to_the_limit():
    text = "Titolo\n" + "parola " * 60
    cut, was_cut = guard.clip(text, 100)
    assert was_cut and cut == text[:100].rsplit(" ", 1)[0].rstrip() and len(cut) > 90  # at a word, not at the title
    assert guard.clip("Titolo\n" + "x" * 500, 100) == (("Titolo\n" + "x" * 500)[:100], True)  # no word to cut at: the limit


def test_a_text_cut_at_a_line_end_past_half_the_limit_and_a_newline_at_the_start_is_no_empty_text():
    lines = "riga di testo\n" * 50
    assert guard.clip(lines, 100) == ("\n".join(["riga di testo"] * 7), True)
    cut, was_cut = guard.clip("\n" + "x" * 500, 100)
    assert was_cut and cut.endswith("x" * 99) and len(cut) == 100
    assert guard.clip("short", 100) == ("short", False)


def eml_with(plain: str, page: str) -> bytes:
    mail = EmailMessage()
    mail["From"] = "a@studio.example"
    mail.set_content(plain)
    mail.add_alternative(f"<html><body><p>{page}</p></body></html>", subtype="html")
    return mail.as_bytes()


def test_a_mail_whose_plain_part_is_a_stub_is_read_from_its_html_part():
    content = "La perizia e il verbale dell'udienza sono allegati; si chiede conferma entro lunedi. " * 3
    out = read_as("eml", "a.eml", eml_with("Visualizza questo messaggio in HTML.", content))
    assert content.strip() in out.text and "Visualizza" not in out.text


def test_a_mail_whose_two_parts_say_the_same_is_read_from_its_plain_part():
    same = "La perizia e il verbale dell'udienza sono allegati."
    out = read_as("eml", "a.eml", eml_with(same, same + " Cordiali saluti, Studio Verdi"))
    assert same in out.text and "Cordiali" not in out.text
    assert "Studio Verdi" in read_as("eml", "a.eml", eml_with("", "Studio Verdi")).text  # no plain part at all


def test_a_csv_error_that_is_not_a_long_cell_says_so(monkeypatch):
    def reader(*_args, **_kwargs):
        raise csv.Error("unexpected end of data")

    monkeypatch.setattr(formats.csv, "reader", reader)
    out = read_as("csv", "a.csv", b"a;b\n1;2\n")
    assert out.notes == ["CSV non valido: letto come testo"] and out.text.startswith("a;b")


def test_a_msg_attachment_is_a_message_when_it_says_so_and_an_ole_object_when_it_says_that():
    out = read_as("msg", "a.msg", fx.msg(ole=True))
    assert out.text.count("Rinviata al 9 maggio.") == 1  # the forwarded message, read in place
    assert out.notes == ["Oggetto OLE incorporato Spese.xls non letto: vedere l'originale"] and not out.complete
    assert [n for n, _, _ in out.parts] == ["atto.pdf"]
    plain = read_as("msg", "a.msg", fx.msg())
    assert plain.notes == [] and "Oggetto OLE" not in plain.text


def convert_through(program: str, instances: list[LibreOffice], monkeypatch, wait) -> None:
    """Every instance converts once, at the same time, through a program that does not start: `wait` is what each one does."""
    def run(command, timeout, data=None, env=None, cwd=None):
        wait()
        (Path(command[command.index("--outdir") + 1]) / "input.pdf").write_bytes(b"%PDF-1.4")
        return CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(guard, "run", run)
    with ThreadPoolExecutor(len(instances)) as pool:
        assert [out[:4] for out in pool.map(lambda lo: lo.convert(b"x", ".doc"), instances)] == [b"%PDF"] * len(instances)


def test_conversion_slots_are_the_instances_own(tmp_path, monkeypatch):
    program = fx.fake_soffice(tmp_path, "")
    assert LibreOffice(program).parallel == libreoffice.PARALLEL
    three = LibreOffice(program, parallel=3)  # three at once, not the two a process-wide limit would allow
    gate = threading.Barrier(3, timeout=20)
    convert_through(program, [three] * 3, monkeypatch, gate.wait)
    gate = threading.Barrier(2, timeout=20)  # two instances of one slot each: neither waits for the other
    convert_through(program, [LibreOffice(program, parallel=1), LibreOffice(program, parallel=1)], monkeypatch, gate.wait)
    inside, peak, lock = [0], [0], threading.Lock()

    def one_at_a_time() -> None:
        with lock:
            inside[0] += 1
            peak[0] = max(peak[0], inside[0])
        threading.Event().wait(0.05)
        with lock:
            inside[0] -= 1

    single = LibreOffice(program, parallel=1)
    convert_through(program, [single] * 4, monkeypatch, one_at_a_time)
    assert peak[0] == 1
    with pytest.raises(ValueError, match="at least 1"):
        LibreOffice(program, parallel=0)


# ---- rfc/101: the converter follows no link ---------------------------------------------------------------------------

REGISTRY = "user/registrymodifications.xcu"


def registry_seen_by(tmp_path: Path, template: str | None) -> str:
    """The user registry LibreOffice finds in the profile of a conversion."""
    import json

    script = fx_script("seen = {", 'seen = {"registry": (outdir / "profile" / "user" / "registrymodifications.xcu").read_text(encoding="utf-8"), ')
    read("verbale.doc", fx.cfb({"WordDocument": bytes(5000)}), LibreOffice(fx.fake_soffice(tmp_path, script), template))
    return json.loads((tmp_path / "seen.json").read_text())["registry"]


def fx_script(old: str, new: str) -> str:
    from test_formats import CONVERTS

    return CONVERTS.replace(old, new)


def test_each_profile_says_links_are_not_followed_macros_off_and_no_network_whatever_a_template_says(tmp_path):
    for given in (None, "template"):
        folder = tmp_path / str(given)
        folder.mkdir()
        template = None
        if given:
            (folder / "template" / "user").mkdir(parents=True)
            (folder / "template" / REGISTRY).write_text(
                '<oor:items xmlns:oor="x"><item oor:path="/a"><prop oor:name="b" oor:op="fuse"><value>kept</value></prop></item>'
                "</oor:items>", encoding="utf-8")
            template = str(folder / "template")
        registry = registry_seen_by(folder, template)
        assert registry.count("<oor:items") == 1 and registry.rstrip().endswith("</oor:items>")
        for name, value in (("BlockUntrustedRefererLinks", "true"), ("MacroSecurityLevel", "3"), ("DisableMacrosExecution", "true"),
                            ("Link", "2"), ("ooInetProxyType", "2"), ("ooInetHTTPProxyPort", "1"), ("ooInetNoProxy", "")):
            assert f'oor:name="{name}" oor:op="fuse"><value>{value}</value>' in registry
        if template:  # the template's own settings stay, before ours: the last word is the module's
            assert registry.index("kept") < registry.index("BlockUntrustedRefererLinks")


def test_a_template_whose_registry_is_cut_short_does_not_leave_the_profile_unlocked(tmp_path):
    (tmp_path / "template" / "user").mkdir(parents=True)
    (tmp_path / "template" / REGISTRY).write_text("<oor:items", encoding="utf-8")
    registry = registry_seen_by(tmp_path, str(tmp_path / "template"))
    assert registry.startswith("<?xml") and "BlockUntrustedRefererLinks" in registry


class _Hit(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        self.request.settimeout(1)
        try:
            first = self.rfile.readline(300).decode("latin-1").strip()
        except OSError:
            first = ""
        self.server.hits.append(first or "(connected)")  # type: ignore[attr-defined]
        try:
            self.wfile.write(b"HTTP/1.0 404 Not Found\r\nContent-Length: 0\r\n\r\n")
        except OSError:
            pass


@pytest.fixture
def listener():
    """A server on this machine that answers 404 and keeps the first line of every request it gets."""
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Hit)
    server.daemon_threads = True
    server.hits = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def remote_picture(kind: str, url: str) -> tuple[bytes, str]:
    """A file of this kind showing a picture that lives at `url`, and its extension."""
    if kind == "odt":
        return fx.odf("text", '<office:text><text:p>prima<draw:frame xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0" '
                              'draw:name="i" text:anchor-type="as-char" svg:width="2cm" svg:height="2cm">'
                              f'<draw:image xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="{url}/pic.png" xlink:type="simple" '
                              'xlink:show="embed" xlink:actuate="onLoad"/></draw:frame>dopo</text:p></office:text>'), ".odt"
    word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    body = (f'<w:document xmlns:w="{word}" xmlns:r="{rel}" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<w:body><w:p><w:r><w:t>prima</w:t></w:r><w:r><w:drawing><wp:inline><wp:extent cx="900000" cy="900000"/><a:graphic>'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="x"/>'
            '<pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:link="rId9"/></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/>'
            '<a:ext cx="900000" cy="900000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData>'
            '</a:graphic></wp:inline></w:drawing></w:r></w:p><w:p><w:r><w:t>dopo</w:t></w:r></w:p></w:body></w:document>')
    package = "http://schemas.openxmlformats.org/package/2006/relationships"
    types = "http://schemas.openxmlformats.org/package/2006/content-types"
    return fx.build_zip({
        "[Content_Types].xml": f'<?xml version="1.0"?><Types xmlns="{types}"><Default Extension="rels" ContentType="application/'
                               'vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                               'wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": f'<?xml version="1.0"?><Relationships xmlns="{package}"><Relationship Id="rId1" Type="{rel}/officeDocument" '
                       'Target="word/document.xml"/></Relationships>',
        "word/document.xml": body,
        "word/_rels/document.xml.rels": f'<?xml version="1.0"?><Relationships xmlns="{package}"><Relationship Id="rId9" Type="{rel}/image" '
                                        f'Target="{url}/pic.png" TargetMode="External"/></Relationships>'}), ".docx"


@needs_soffice
@pytest.mark.parametrize("kind", ["odt", "docx", "doc"])
def test_a_file_that_shows_a_remote_picture_makes_no_request_while_it_is_converted(kind, listener, monkeypatch):
    url = f"http://127.0.0.1:{listener.server_address[1]}"
    data, extension = remote_picture("odt" if kind == "doc" else kind, url)
    if kind == "doc":  # an old Word file that holds the link as a field, as the program writes one
        data, extension = REAL.convert(data, extension, "doc"), ".doc"
    assert listener.hits == []
    converted = REAL.convert(data, extension)
    assert converted[:4] == b"%PDF" and listener.hits == []
    pytest.importorskip("pypdfium2")
    assert "prima" in pdf_text(converted) and "dopo" in pdf_text(converted)  # the text is converted all the same
    monkeypatch.setattr(libreoffice, "_lock_down", lambda profile: None)  # the profile alone is what stopped it
    REAL.convert(data, extension)
    assert listener.hits, f"a {kind} file did not ask for its picture even without the lock: the test proves nothing"
