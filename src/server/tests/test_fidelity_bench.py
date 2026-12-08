"""The fidelity bench (evals.fidelity) judges a reading to the character: these pin how it tells a figure read whole
from one read with its spacing changed, one altered by a character and one missing, and that the values it invents
carry valid check characters, so a reading it calls wrong is wrong."""

import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from doc_extract import identifiers

from evals import fidelity


@pytest.mark.parametrize(("token", "text", "verdict"), [
    ("1.250,00", "il saldo di € 1.250,00 al", "exact"),
    ("IT60 X054 2811", "IBAN IT60X0542811 intestato", "exact"),  # the spaces of a grouped code may go
    ("1.250,00", "il saldo di € 1. 250,00 al", "spacing"),
    ("1.250,00", "il saldo di € 1.250,001 al", "altered"),  # run on into its footnote mark
    ("1.250,00", "il saldo di € 1.256,00 al", "altered"),
    ("27/08/2022", "scade il 27/08/20223.", "altered"),
    ("1.250,00", "il saldo è stato pagato", "missing"),
])
def test_a_token_is_exact_spaced_altered_or_missing(token, text, verdict):
    assert fidelity.token_class(token, text)[0] == verdict


def test_a_row_is_whole_only_when_one_line_holds_its_cells_in_order():
    row = ["14/03/2024", "Bonifico", "8.438,20"]
    assert fidelity.row_whole(row, "14/03/2024 | Bonifico | 8.438,20\n")
    assert not fidelity.row_whole(row, "14/03/2024 | Bonifico\n8.438,20")
    assert not fidelity.row_whole(row, "Bonifico 14/03/2024 8.438,20")


def test_the_invented_identifiers_pass_their_checks():
    rng = random.Random(7)
    for _ in range(100):
        values = f"{fidelity.codice_fiscale(rng)} P.IVA {fidelity.partita_iva(rng)} {fidelity.iban(rng)}"
        assert identifiers.verify(values) == identifiers.Verified(values)


def test_compare_counts_the_keys_one_engine_read_exactly_and_the_other_did_not(tmp_path, capsys):
    import json
    (tmp_path / "truth.json").write_text(json.dumps({"doc-0": {"keys": [["1.250,00", "amount"], ["27/08/2022", "date"]],
                                                               "rows": [], "lines": [], "layout": "atto"}}))
    for folder, text, status in (("a", "€ 1.250,00 il 27/08/2022", "read"), ("b", "€ 1.256,00 il 27/08/2022", "read"),
                                 ("c", "€ 1.256,00 il 27/08/2022", "uncertain")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "doc-0__scan.json").write_text(json.dumps({"pages": [text], "quality": [{"status": status}]}))
    fidelity.compare(tmp_path, ["a", "b", "c"])
    out = capsys.readouterr().out
    assert "a only: 1   b only: 0   of 2 keys" in out
    assert "  50.00    1(  1)" in out and "  50.00    1(  0)" in out  # silent only where the page was not marked


@pytest.mark.parametrize("variant", sorted(fidelity.HARD_VARIANTS | fidelity.EXTREME_VARIANTS))
def test_every_hard_and_extreme_variant_makes_a_page_from_the_page(variant):
    pytest.importorskip("numpy")
    image_module = pytest.importorskip("PIL.Image")
    if not (fidelity.FONTS / "DejaVuSans.ttf").exists():
        pytest.skip("DejaVu fonts")
    from PIL import ImageDraw
    page = image_module.new("RGB", (620, 877), "white")
    for y in range(80, 400, 24):
        ImageDraw.Draw(page).text((60, y), "Il saldo di 1.250,00 al 27/08/2022", fill="black")
    out = fidelity.degrade(page, variant, 3)
    assert out.mode == "RGB" and out.getbbox() and out.tobytes() != page.tobytes()


def test_a_long_file_is_read_as_production_reads_it_its_text_layer_exact_and_every_other_page_by_the_engine(
        tmp_path, monkeypatch):
    pytest.importorskip("numpy")
    pytest.importorskip("reportlab")
    pdfium = pytest.importorskip("pypdfium2")
    image_module = pytest.importorskip("PIL.Image")
    if not (fidelity.FONTS / "DejaVuSans.ttf").exists():
        pytest.skip("DejaVu fonts")
    import json

    from daylex_server.casefile import fascicolo, ocr

    scans = tmp_path / "set"
    scans.mkdir()
    (scans / "truth.json").write_text(json.dumps({"doc-0": {"layout": "atto", "lines": ["Saldo 1.250,00"], "rows": [],
                                                            "keys": [["1.250,00", "amount"]]}}))
    from PIL import ImageDraw
    for name, mode, white in (("doc-0__scan.jpg", "RGB", "white"), ("doc-0__fax.png", "1", 1)):
        sheet = image_module.new(mode, (620, 877), white)
        ImageDraw.Draw(sheet).rectangle((60, 80, 560, 120), fill=0)
        sheet.save(scans / name)
    out = tmp_path / "long"
    out.mkdir()
    fidelity.long_make(out, 40, [scans], every=3)
    units = json.loads((out / "long.json").read_text())
    assert [u["first"] for u in units[1:]] == [u["last"] + 1 for u in units[:-1]] and units[-1]["last"] >= 40
    assert {"native", "scan", "turned", "blank"} <= {u["kind"] for u in units}
    document = pdfium.PdfDocument(str(out / "long.pdf"))
    turned = next(u["first"] for u in units if u["kind"] == "turned")
    shown = document[turned - 1].render(scale=0.2).to_pil()
    assert len(document) == units[-1]["last"] and shown.height > shown.width  # /Rotate shows the sideways scan upright
    document.close()

    read = []

    def page(image):  # an engine that finds words wherever there is ink, and none on a white sheet
        import io
        read.append(image)
        if image_module.open(io.BytesIO(image)).convert("L").getextrema()[0] > 200:
            return ocr.OcrResult("", "empty", None, 0)
        return ocr.OcrResult("Pagina letta dal motore.", "read", 90, 4)

    monkeypatch.setenv("OCR_WORKER_SOCKET", str(tmp_path / "unused.sock"))
    monkeypatch.setattr(ocr, "read_page", page)
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", -1)  # out of time: every scanned page left for later
    monkeypatch.setattr(fascicolo, "OCR_BATCH_PAGES", 4)
    fidelity.long_read(out)
    got = json.loads((out / "long-read" / "long.json").read_text())
    assert not read and got["pending"]
    monkeypatch.setattr(fascicolo, "OCR_DOCUMENT_SECONDS", 900)
    fidelity.long_read(out)  # run again, it goes on from where the stopped run left
    got = json.loads((out / "long-read" / "long.json").read_text())
    engine_pages = sum(u["last"] - u["first"] + 1 for u in units if u["kind"] != "native")
    assert len(read) == engine_pages and not got["pending"] and got["times"]["batches"] > 2
    report = fidelity.long_score(out)
    native = report["variants"]["native"]
    assert native["exact"] == sum(native.get(k, 0) for k in ("exact", "spacing", "altered", "missing")) > 0
    assert report["blank_with_text"] == 0 and report["blank"] >= 1
    # rfc/069: every scan was read in the background, none at the attachment; the card says them all the same.
    by_ocr = sum(m == "ocr" and s == "read" for m, s in zip(got["method"], got["status"], strict=True))
    assert report["notes_match_coverage"] and got["notes"][0].startswith(f"{by_ocr} pagine lette con OCR")


def test_the_bench_reads_with_the_layout_reader_the_ocr_unit_names(tmp_path, monkeypatch):
    from daylex_server import ocr_worker
    from daylex_server.kit.config import read_env_file

    seen = []
    monkeypatch.setitem(sys.modules, "page_ocr", SimpleNamespace(plain_text=str))  # the OCR venv's, not the API's
    monkeypatch.setattr(ocr_worker, "minicpm", lambda env: seen.append(env))
    unit = read_env_file(Path(fidelity.__file__).resolve().parents[1] / "deploy" / "ocr.env")
    for key in ("OCR_LAYOUT_PROVIDER", "OCR_LAYOUT_DEFORM"):
        monkeypatch.delenv(key, raising=False)
    fidelity.engine("minicpm", "http://127.0.0.1:18499", "minicpm-ocr", "layout", "", tmp_path)
    monkeypatch.setenv("OCR_LAYOUT_PROVIDER", "")  # a reading set by hand: V3's own reader
    monkeypatch.setenv("OCR_LAYOUT_DEFORM", "0")
    fidelity.engine("minicpm", "http://127.0.0.1:18499", "minicpm-ocr", "layout", "", tmp_path)
    assert (seen[0]["OCR_LAYOUT_PROVIDER"], seen[0]["OCR_LAYOUT_DEFORM"]) == (
        unit["OCR_LAYOUT_PROVIDER"], unit["OCR_LAYOUT_DEFORM"])
    assert (seen[1]["OCR_LAYOUT_PROVIDER"], seen[1]["OCR_LAYOUT_DEFORM"]) == ("", "0")
