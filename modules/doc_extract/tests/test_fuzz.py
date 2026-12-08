"""A file that is not what it says, however it came to be that way, is a note and never an exception: every sample of
`doc_extract.samples`, cut short or with bits flipped by a generator seeded by the sample's name, goes through `sniff`
and `read`. The cases are the same on every run, so a failure names the sample and the variant that reproduces it."""

import io
import random

import pytest

from doc_extract import ITALIAN, formats, pages
from doc_extract import samples as fx


def engine(picture: bytes) -> pages.OcrPage:
    return pages.OcrPage("Testo letto", "read")


def tiff() -> bytes:
    """Two pages, for the reader that takes a TIFF apart (Pillow comes with the `pdf` extra)."""
    image = pytest.importorskip("PIL.Image")
    out = io.BytesIO()
    first, second = image.new("L", (40, 30), 200), image.new("L", (40, 30), 90)
    first.save(out, "TIFF", save_all=True, append_images=[second])
    return out.getvalue()


PARAGRAPH = '<w:p><w:r><w:t>Atto</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cella</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
SAMPLES = {
    "a.pdf": fx.pdf("Atto di citazione", "Seconda pagina"), "a.png": fx.PNG, "a.xlsx": fx.xlsx(), "a.pptx": fx.pptx(),
    "a.docx": fx.docx(PARAGRAPH, ("word/footnotes.xml", f"<w:footnotes {fx.W_NS}><w:footnote w:id='1'/></w:footnotes>")),
    "a.odt": fx.odt(), "a.ods": fx.ods(), "a.odp": fx.odp(), "a.eml": fx.eml(), "a.msg": fx.msg(), "a.rtf": fx.RTF,
    "a.html": fx.HTML, "a.xml": fx.FATTURA.encode(), "a.csv": fx.CSV, "a.txt": b"Riga uno\nRiga due\n",
    "a.p7m": fx.p7m(fx.PDF), "a.tsd": fx.tsd(fx.PDF), "a.doc": fx.cfb({"WordDocument": bytes(5000)}),
    "a.zip": fx.build_zip({"a.txt": "uno", "dentro/b.txt": "due"}), "a.heic": fx.heic_photo(),
    "scan.pdf": fx.pdf("Testo", invisible=True),  # a page the engine has to read: it is rendered first
}
CASES = 150


def variants(name: str, data: bytes):
    """The sample cut at random, then with some of its bits flipped where a format keeps its structure (the first and the
    last kilobyte) and anywhere."""
    chance = random.Random(name)
    for index in range(CASES):
        if index % 3 == 0:
            yield index, data[:chance.randrange(len(data))]
            continue
        flipped = bytearray(data)
        for _ in range(chance.randint(1, 8)):
            span = (0, min(1024, len(data))) if index % 3 == 1 else (max(0, len(data) - 1024), len(data))
            flipped[chance.randrange(*span) if chance.random() < 0.8 else chance.randrange(len(data))] ^= 1 << chance.randrange(8)
        yield index, bytes(flipped)


@pytest.mark.parametrize("name", [*SAMPLES, "a.tif"])
def test_a_cut_or_flipped_sample_is_sniffed_and_read_without_an_exception(name):
    escaped: dict[str, str] = {}
    sample = SAMPLES.get(name) or tiff()
    original = formats.sniff(name, sample)
    assert original is not None
    for index, data in variants(name, sample):
        step = "sniffed"
        try:
            for kind in {formats.sniff(name, data), original} - {None}:  # what it is now, and what it was before the damage
                step = f"read as {kind}"
                formats.read(kind, name, data, locale=ITALIAN, ocr=engine)
        except Exception as e:  # noqa: BLE001 - what escapes is the finding
            escaped.setdefault(f"{type(e).__name__}: {str(e)[:80]}", f"variant {index}, {step}")
    assert not escaped, f"{name}: {escaped}"


def test_the_variants_are_the_same_on_every_run():
    first, again = list(variants("a.eml", SAMPLES["a.eml"])), list(variants("a.eml", SAMPLES["a.eml"]))
    assert first == again and len({data for _, data in first}) > CASES // 2
