"""The fidelity bench (evals.fidelity) judges a reading to the character: these pin how it tells a figure read whole
from one read with its spacing changed, one altered by a character and one missing, and that the values it invents
carry valid check characters, so a reading it calls wrong is wrong."""

import random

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


@pytest.mark.parametrize("variant", sorted(fidelity.HARD_VARIANTS))
def test_every_hard_variant_makes_a_page_from_the_page(variant):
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
