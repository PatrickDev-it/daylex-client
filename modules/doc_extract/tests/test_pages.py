"""PDFs and photos, page by page: a PDF's own text, the pages without a usable text layer read by the caller's engine
within its time, and every outcome said in the reader's language. The PDFs are built in code (`samples.pdf`); the
engine is a stand-in that answers by page, so each outcome is the one the test asks for."""

import io
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

from PIL import Image

from doc_extract import ENGLISH, ITALIAN, OcrPage, formats, pages
from doc_extract import samples as fx

ATTO = ("Il Tribunale di Milano, in persona del giudice unico, ha pronunciato la seguente sentenza nella causa "
        "iscritta al n. 1234/2025 R.G.")
PERIZIA = "Relazione del consulente tecnico d'ufficio sui vizi dell'immobile, depositata il 12 marzo 2025."
RECIPE = ("Lemon cake for eight: mix 200 g of flour, 150 g of sugar and three eggs, then bake for 40 minutes at "
          "180 degrees.")


class Engine:
    """Answers each image with the next prepared page, and counts what it was given."""

    def __init__(self, *answers: OcrPage) -> None:
        self.answers = list(answers)
        self.images: list[bytes] = []
        self.lock = threading.Lock()

    def __call__(self, image: bytes) -> OcrPage:
        with self.lock:
            self.images.append(image)
            return self.answers.pop(0) if self.answers else OcrPage("Pagina letta dall'OCR.", "read", 90.0)


def test_each_page_gives_its_own_text_in_order():
    out = pages.read_pdf(fx.pdf(ATTO, PERIZIA), locale=ITALIAN)
    assert [(p.number, p.text, p.method, p.status, p.chars) for p in out.pages] == [
        (1, ATTO, "native", "read", len(ATTO)), (2, PERIZIA, "native", "read", len(PERIZIA))]
    assert (out.total, out.scanned, out.ocr, out.left, out.notes) == (2, 0, 0, [], [])


def test_a_page_of_several_lines_is_cleaned_as_a_reader_quotes_it(tmp_path):
    source = tmp_path / "atto.pdf"
    source.write_bytes(fx.pdf("Il ricorrente chiede la condanna della con-\nvenuta al pagamento di euro 12.500,00 oltre "
                              "interessi."))
    page = pages.read_pdf(source, locale=ITALIAN).pages[0]  # from a path, as a file of gigabytes is read
    assert page.text == "Il ricorrente chiede la condanna della convenuta al pagamento di euro 12.500,00 oltre interessi."


@pytest.mark.parametrize("mark", [7, 9])  # 9 against 11 is how ReportLab sets <super>
def test_a_footnote_mark_never_runs_into_the_figure_or_the_word_before_it(mark):
    out = pages.read_pdf(fx.pdf("Il compenso di euro 42.956,56^1^ scade il 27/08/2022^3^, ai sensi dell'art. 2770 "
                                "c.c.^12^ e del comma 2 per 15 giorni.", mark=mark))
    assert out.pages[0].text == ("Il compenso di euro 42.956,56¹ scade il 27/08/2022³, ai sensi dell'art. 2770 c.c.¹² "
                                 "e del comma 2 per 15 giorni.")


def test_an_invisible_text_layer_is_a_scanners_reading_and_the_engine_reads_the_page():
    misread = ATTO.replace("1234/2025", "1284/2825")
    alone = pages.read_pdf(fx.pdf(misread, invisible=True), locale=ITALIAN).pages[0]
    assert (alone.method, alone.status, alone.reason, alone.text) == ("ocr", "unread", "invisible_text", misread)
    engine = Engine(OcrPage(ATTO, "read"))
    read = pages.read_pdf(fx.pdf(misread, invisible=True), engine=engine, locale=ITALIAN)
    assert ([(p.method, p.status, p.text) for p in read.pages], read.scanned, len(engine.images)) == (
        [("ocr", "read", ATTO)], 1, 1)
    assert pages.read_pdf(fx.pdf(ATTO), engine=engine).pages[0].method == "native"


def test_a_page_without_text_goes_to_the_engine_rendered_at_its_resolution():
    engine = Engine(OcrPage("Verbale di udienza del 3 aprile 2025.", "read", 88.0))
    out = pages.read_pdf(fx.pdf(ATTO, ""), engine=engine, locale=ITALIAN)
    scan = out.pages[1]
    assert (scan.method, scan.status, scan.text, scan.reason, scan.confidence) == (
        "ocr", "read", "Verbale di udienza del 3 aprile 2025.", "", 88.0)
    assert (out.scanned, out.ocr, out.notes) == (1, 1, [])
    image = Image.open(io.BytesIO(engine.images[0]))
    assert (image.format, image.mode) == ("PNG", "L")
    assert abs(image.size[0] - 595 * 300 / 72) < 1.5 and abs(image.size[1] - 842 * 300 / 72) < 1.5  # A4 at 300 dpi


def test_a_rendered_page_stays_within_the_pixels_allowed():
    engine = Engine()
    pages.read_pdf(fx.pdf(""), engine=engine, max_pixels=1_000_000)
    width, height = Image.open(io.BytesIO(engine.images[0])).size
    assert width * height <= 1_010_000 and width < 595 * 300 / 72  # each side rounded up to a whole pixel
    assert pages.render_scale(595, 842, 300 / 72) == 300 / 72
    assert (pages.render_scale(14400, 14400, 300 / 72) * 14400) ** 2 <= pages.MAX_PIXELS * 1.000001


def test_without_an_engine_the_scanned_pages_are_said_unread_and_keep_their_text_layer():
    out = pages.read_pdf(fx.pdf(ATTO, "", "p. 3"), locale=ITALIAN)
    assert [(p.status, p.method, p.reason, p.text) for p in out.pages[1:]] == [
        ("unread", "ocr", "sparse_text", ""), ("unread", "ocr", "sparse_text", "p. 3")]
    assert out.notes == ["2 pagine scansionate non lette (OCR non installato)"]


def test_the_time_limit_leaves_pages_for_a_later_reading():
    engine = Engine()
    source = fx.pdf(ATTO, "", "")
    first = pages.read_pdf(source, engine=engine, locale=ITALIAN, ocr_seconds=-1)
    assert (first.left, engine.images, first.notes) == (
        [2, 3], [], ["OCR non concluso nel tempo: 2 pagine scansionate ancora da leggere"])
    later = pages.ocr_pdf(source, first.left, engine, locale=ITALIAN)
    assert [(p.number, p.status, p.text) for p in later.pages] == [
        (2, "read", "Pagina letta dall'OCR."), (3, "read", "Pagina letta dall'OCR.")]
    assert (later.total, later.ocr, later.left) == (3, 2, [])


def test_the_notes_of_a_later_reading_are_said_again_from_the_pages_as_they_stand():
    # 0.7.0: a court file read on in the background kept the counts of its first minutes (07-12, rfc/069).
    source = fx.pdf(ATTO, "", "", "")
    first = pages.read_pdf(source, engine=Engine(), locale=ITALIAN, ocr_seconds=-1)
    assert first.notes == ["OCR non concluso nel tempo: 3 pagine scansionate ancora da leggere"]
    engine = Engine(OcrPage("Ricevuta di notifica.", "read"), OcrPage(status="empty"))
    later = pages.ocr_pdf(source, first.left[:2], engine, locale=ITALIAN, parallel=1)
    assert later.notes == ["1 pagine senza testo leggibile"]  # these two pages alone
    held = {p.number: p for p in first.pages} | {p.number: p for p in later.pages}
    assert pages.ocr_notes(held.values(), ITALIAN) == [
        "OCR non concluso nel tempo: 1 pagine scansionate ancora da leggere", "1 pagine senza testo leggibile"]
    assert all(ITALIAN.said("ocr_pending", note) for note in first.notes)  # what a keeper of the notes takes away


def test_a_failed_and_a_blank_page_are_counted_in_the_notes():
    engine = Engine(OcrPage(status="failed", reason="worker_unavailable"), OcrPage(status="empty"),
                    OcrPage("Il resto della perizia.", "read"))
    out = pages.read_pdf(fx.pdf("p. 1", "p. 2", "p. 3"), engine=engine, locale=ITALIAN, parallel=1)
    assert [(p.status, p.reason, p.text) for p in out.pages] == [
        ("failed", "worker_unavailable", "p. 1"), ("empty", "", "p. 2"), ("read", "", "Il resto della perizia.")]
    assert out.notes == ["1 pagine scansionate non lette (OCR non riuscito)", "1 pagine senza testo leggibile"]


def test_a_page_read_in_part_is_uncertain_and_its_words_are_kept():
    out = pages.read_pdf(fx.pdf(""), engine=Engine(OcrPage("Firma e timbro", "uncertain", None, "unread_regions")))
    assert (out.pages[0].status, out.pages[0].text, out.ocr) == ("uncertain", "Firma e timbro", 1)


def test_an_engine_that_breaks_its_contract_is_stopped_at_once():
    with pytest.raises(ValueError, match="status 'done'"):
        pages.read_pdf(fx.pdf(""), engine=Engine(OcrPage("x", "done")))


def test_a_shared_executor_runs_the_engine_and_is_left_running():
    with ThreadPoolExecutor(1) as pool:
        out = pages.read_pdf(fx.pdf("", ""), engine=Engine(), executor=pool, parallel=1)
        assert out.ocr == 2 and pool.submit(lambda: 1).result() == 1


@pytest.mark.parametrize(("data", "note"), [
    (b"%PDF-1.4\nnot a document at all", "PDF danneggiato o non leggibile"),
    (fx.pdf(ATTO, encrypted=True), "PDF protetto da password"),
])
def test_a_damaged_or_protected_pdf_is_a_note_never_an_exception(data, note):
    out = pages.read_pdf(data, engine=Engine(), locale=ITALIAN)
    assert (out.pages, out.total, out.notes) == ([], 0, [note])


def test_past_the_page_limit_the_pdf_is_cut_and_says_so():
    out = pages.read_pdf(fx.pdf(ATTO, PERIZIA, ATTO), locale=ITALIAN, max_pages=2)
    assert (len(out.pages), out.total, out.notes) == (2, 3, ["lette le prime 2 pagine su 3"])


def test_a_photo_is_one_page_read_by_the_engine():
    assert pages.read_image(fx.PNG, locale=ITALIAN).notes == ["immagine non letta (OCR non installato)"]
    read = pages.read_image(fx.PNG, engine=Engine(OcrPage("Scontrino n. 42", "read", 75.0)))
    assert ([(p.method, p.status, p.text) for p in read.pages], read.ocr, read.notes) == (
        [("ocr", "read", "Scontrino n. 42")], 1, [])
    blank = pages.read_image(fx.PNG, engine=Engine(OcrPage(status="empty")), locale=ITALIAN)
    assert (blank.ocr, blank.notes) == (0, ["immagine senza testo leggibile; verificare l'originale"])


def tiff(count: int, mode: str = "1", compression: str = "group4") -> bytes:
    """A TIFF of `count` pages as a fax archive keeps them, page n `100 + n` pixels wide so an engine can tell it."""
    frames = [Image.new(mode, (100 + n, 140), 1 if mode == "1" else 255) for n in range(1, count + 1)]
    out = io.BytesIO()
    frames[0].save(out, "TIFF", save_all=True, append_images=frames[1:], compression=compression)
    return out.getvalue()


class Widths(Engine):
    """Reads each page as the width the page was given, as a stand-in reads a fax page's number."""

    def __call__(self, image: bytes) -> OcrPage:
        super().__call__(image)
        return OcrPage(f"pagina {Image.open(io.BytesIO(image)).width - 100}", "read")


@pytest.mark.parametrize(("mode", "compression"), [("1", "group4"), ("L", "tiff_lzw")])
def test_a_tiff_of_several_pages_is_read_page_by_page_never_only_the_first(mode, compression):
    data = tiff(3, mode, compression)
    out = pages.read_image(data, engine=Widths(), locale=ITALIAN, parallel=2)
    assert [(p.number, p.status, p.text) for p in out.pages] == [
        (1, "read", "pagina 1"), (2, "read", "pagina 2"), (3, "read", "pagina 3")]
    assert (out.total, out.scanned, out.ocr, out.notes) == (3, 3, 3, [])
    read = formats.read("image", "fax.tif", data, locale=ITALIAN, ocr=Widths())
    assert (read.units, read.complete) == (["pagina 1", "pagina 2", "pagina 3"], True)


def test_a_tiffs_pages_the_time_limit_left_are_read_later():
    data = tiff(3)
    first = pages.read_image(data, engine=Widths(), locale=ITALIAN, ocr_seconds=-1)
    assert (first.left, first.notes) == (
        [1, 2, 3], ["OCR non concluso nel tempo: 3 pagine scansionate ancora da leggere"])
    later = pages.ocr_image(data, [2, 3], Widths(), locale=ITALIAN)
    assert ([(p.number, p.text) for p in later.pages], later.total) == ([(2, "pagina 2"), (3, "pagina 3")], 3)
    with pytest.raises(pages.Damaged):
        pages.ocr_image(fx.PNG, [1], Widths())


def test_a_tiffs_pages_without_an_engine_or_without_pillow_are_said_unread(monkeypatch):
    data = tiff(4)
    none = pages.read_image(data, locale=ITALIAN)
    assert ([p.status for p in none.pages], none.notes) == (
        ["unread"] * 4, ["4 pagine scansionate non lette (OCR non installato)"])
    monkeypatch.setattr(pages, "_tiff", lambda data: None)
    alone = formats.read("image", "fax.tif", data, locale=ITALIAN, ocr=Engine(OcrPage("Prima pagina", "read")))
    assert (alone.units, alone.complete, alone.notes) == (
        ["Prima pagina"], False, ["altre 3 pagine dell'immagine non lette"])


def test_a_tiff_page_that_does_not_decode_fails_alone(monkeypatch):
    frame = pages._frame

    def broken(image, number, max_pixels):
        if number == 2:
            raise pages._Unrendered("image_damaged")
        return frame(image, number, max_pixels)

    monkeypatch.setattr(pages, "_frame", broken)
    out = pages.read_image(tiff(3), engine=Widths(), locale=ITALIAN)
    assert [(p.status, p.reason) for p in out.pages] == [("read", ""), ("failed", "image_damaged"), ("read", "")]
    assert out.notes == ["1 pagine scansionate non lette (OCR non riuscito)"]


def test_a_tiffs_pages_are_counted_on_its_directories_without_decoding_any():
    assert [pages.image_pages(tiff(n)) for n in (1, 2, 5)] == [1, 2, 5]
    assert pages.image_pages(fx.PNG) == 1
    looped = b"MM\x00*\x00\x00\x00\x08" + b"\x00\x00" + b"\x00\x00\x00\x08"  # a directory that names itself next
    cut = b"II*\x00" + (1 << 20).to_bytes(4, "little")  # a first directory past the end of the file
    assert (pages.image_pages(looped), pages.image_pages(cut)) == (1, 1)


def test_a_tiff_page_larger_than_allowed_is_scaled_down_before_the_engine():
    engine = Engine()
    pages.read_image(tiff(2), engine=engine, max_pixels=100 * 50)
    assert all(Image.open(io.BytesIO(image)).width * Image.open(io.BytesIO(image)).height <= 100 * 50
               for image in engine.images)


def test_read_gives_a_pdf_page_by_page_in_another_domain_and_language():
    complete = formats.read("pdf", "recipe.pdf", fx.pdf(RECIPE, RECIPE.upper()), locale=ENGLISH)
    assert (complete.units, complete.unit, complete.complete) == ([RECIPE, RECIPE.upper()], "page", True)
    scanned = formats.read("pdf", "recipe.pdf", fx.pdf(RECIPE, ""), locale=ENGLISH)
    assert (scanned.complete, scanned.notes) == (False, ["1 scanned pages not read (no OCR engine)"])
    photo = formats.read("image", "receipt.png", fx.PNG, ocr=Engine(OcrPage("Receipt no. 42", "read")))
    assert (photo.units, photo.complete) == (["Receipt no. 42"], True)


def test_clean_text_joins_a_word_broken_at_a_line_end_and_tidies_the_spaces():
    assert pages.clean("con-\nvenuta\r\n\r\n\r\n\r\nil  giorno\x00 \u00a0dopo\ufffe") == "convenuta\n\nil giorno dopo"


# rfc/109: a scan the filing system stamped has a text layer of one line, and its act is the picture under it.
STAMP = "Depositato telematicamente il 12/03/2025 alle ore 10:42 - R.G. n. 1234/2025 - Tribunale di Milano, sez. II civile"


def typed(chars: int) -> str:
    """A page of text of about `chars` characters, in lines of 80 as a typed page has them."""
    words, lines, line = ((ATTO + " ") * (chars // len(ATTO) + 1))[:chars].split(" "), [], ""
    for word in words:
        if len(line) + len(word) + 1 > 80:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return "\n".join([*lines, line])


def test_a_scan_with_a_stamp_goes_to_the_engine_and_keeps_the_stamp():
    engine = Engine(OcrPage("Atto di citazione.", "read", 91.0))
    out = pages.read_pdf(fx.pdf(STAMP, images={0: [fx.PAGE_BOX]}), engine=engine, locale=ITALIAN)
    page = out.pages[0]
    assert (page.method, page.status, page.reason, page.layer) == ("ocr", "read", "", STAMP)  # the engine's reason
    assert (page.text, page.confidence, out.scanned, out.ocr, len(engine.images)) == (
        f"{STAMP}\n\nAtto di citazione.", 91.0, 1, 1, 1)


def test_the_stamp_is_not_said_twice_when_the_engine_read_it_too():
    engine = Engine(OcrPage(f"Atto di citazione.\n{STAMP.replace(' - ', '  -  ')}", "read"))
    page = pages.read_pdf(fx.pdf(STAMP, images={0: [fx.PAGE_BOX]}), engine=engine).pages[0]
    assert page.text.count("Depositato") == 1


def test_without_an_engine_a_scan_with_a_stamp_is_unread_and_keeps_its_stamp():
    out = pages.read_pdf(fx.pdf(STAMP, images={0: [fx.PAGE_BOX]}), locale=ITALIAN)
    page = out.pages[0]
    assert (page.status, page.reason, page.text, out.scanned) == ("unread", "image_page", STAMP, 1)
    assert out.notes == ["1 pagine scansionate non lette (OCR non installato)"]


def test_a_later_reading_of_a_scan_with_a_stamp_keeps_the_stamp_too():
    source = fx.pdf(ATTO, STAMP, images={1: [fx.PAGE_BOX]})
    first = pages.read_pdf(source, engine=Engine(), ocr_seconds=-1)
    assert first.left == [2]
    later = pages.ocr_pdf(source, first.left, Engine(OcrPage("Sentenza.", "read")))
    assert (later.pages[0].layer, later.pages[0].text) == (STAMP, f"{STAMP}\n\nSentenza.")


@pytest.mark.parametrize(("name", "box", "chars"), [
    ("a scan with margins", (36, 36, 523, 770), len(STAMP)),
    ("a scan with a stamp of four hundred characters", fx.PAGE_BOX, 400),
])
def test_a_scan_whatever_its_margins_or_stamp_goes_to_the_engine(name, box, chars):
    engine = Engine()
    out = pages.read_pdf(fx.pdf(typed(chars), images={0: [box]}), engine=engine)
    assert (out.pages[0].method, out.scanned, len(engine.images)) == ("ocr", 1, 1), name
    assert pages.read_pdf(fx.pdf(typed(chars), images={0: [box]})).pages[0].reason == "image_page"


@pytest.mark.parametrize(("name", "boxes", "chars"), [
    ("a letterhead's logo on a typed page", [(56, 740, 120, 60)], 2500),
    ("a logo on a page of six hundred characters", [(56, 740, 120, 60)], 600),
    ("a figure over a quarter of the page", [(100, 300, 400, 300)], 800),
    ("a figure over half of it", [(0, 0, 595, 421)], 1200),
    ("a photograph with its caption", [(0, 100, 595, 600)], 100),
    ("a page whose every pixel is a picture, under a typed text", [fx.PAGE_BOX], 2800),
    ("no picture at all", [], len(STAMP)),
])
def test_a_page_of_text_with_some_picture_is_read_by_its_own_layer(name, boxes, chars):
    engine = Engine()
    out = pages.read_pdf(fx.pdf(typed(chars), images={0: boxes}), engine=engine)
    assert (out.pages[0].method, out.pages[0].layer, out.scanned, engine.images) == ("native", "", 0, []), name


def test_a_picture_in_a_form_is_measured_where_the_page_puts_it():
    scan = fx.pdf(STAMP, images={0: [fx.PAGE_BOX]}, framed=(1, 0, 0, 1, 0, 0))
    assert pages.read_pdf(scan).pages[0].reason == "image_page"
    small = fx.pdf(STAMP, images={0: [fx.PAGE_BOX]}, framed=(0.5, 0, 0, 0.5, 100, 100))  # a quarter of the page
    assert pages.read_pdf(small).pages[0].reason == ""


def test_a_picture_drawn_three_times_covers_the_page_once():
    assert pages.read_pdf(fx.pdf(STAMP, images={0: [fx.PAGE_BOX] * 3})).pages[0].reason == "image_page"
    thirds = fx.pdf(STAMP, images={0: [(0, 0, 595, 281)] * 3})  # three times a third of the page, the same third
    assert pages.read_pdf(thirds).pages[0].reason == ""


def test_the_thresholds_are_the_ones_measured():
    assert (pages.IMAGE_SHARE, pages.TEXT_DENSITY) == (0.75, 1.0)
    box = (0.0, 0.0, 100.0, 100.0)
    assert pages._covered([(0.0, 0.0, 50.0, 100.0)], box) == 0.5
    assert pages._covered([(0.0, 0.0, 100.0, 100.0), (20.0, 20.0, 60.0, 60.0)], box) == 1.0
    assert pages._covered([], box) == 0.0
