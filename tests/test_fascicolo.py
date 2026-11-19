"""The case file's "doc. N": a number given once, kept when other documents go."""

import sqlite3

from paperagent_server.casefile.fascicolo import Store, as_productions


def _attach(store: Store, session: str, name: str, at: float) -> dict:
    return store.add(session, name, "text/plain", f"Contenuto di {name}, pagina unica.".encode(), added=at)


def test_numbers_survive_a_removed_document(tmp_path):
    store = Store(str(tmp_path))
    for at, name in enumerate(["decreto.txt", "fattura.txt", "perizia.txt"]):
        _attach(store, "s", name, at)

    assert store.delete("s", "fattura.txt") == 1
    assert {c["name"]: c["index"] for c in store.cards("s")} == {"decreto.txt": 1, "perizia.txt": 3}
    assert store.read_tool("s", "doc. 3")["summary"].startswith("perizia.txt")
    assert not store.read_tool("s", "doc. 2")["ok"]

    # A new file never takes a freed number; the removed file attached again is a new document.
    assert _attach(store, "s", "contratto.txt", 10)["index"] == 4
    assert _attach(store, "s", "fattura.txt", 11)["index"] == 5
    assert [p[0] for p in store.pages("s")] == [1, 3, 4, 5]

    names = {c["index"]: c["name"] for c in store.cards("s")}
    assert as_productions("Come da [perizia.txt, p. 1].", names) == "Come da (doc. 3)."


def test_the_copy_read_first_does_not_take_the_place_of_the_one_attached_first(tmp_path):
    store = Store(str(tmp_path))
    decree = " ".join(["Il Tribunale di Milano ingiunge a Beta S.p.A. di pagare 27.950,00 euro."] * 8).encode()
    # Read in parallel: the signed copy, attached last, finishes first.
    store.add("s", "decreto_copia.txt", "text/plain", decree + b" ", added=3)
    store.add("s", "perizia.txt", "text/plain", b"Perizia sui pannelli.", added=1)
    assert store.add("s", "decreto.txt", "text/plain", decree, added=0).get("new")
    assert [(c["name"], c["index"]) for c in store.cards("s")] == [("decreto.txt", 1), ("perizia.txt", 2), ("decreto_copia.txt", 3)]
    assert store.aliases("s") == {}


def test_a_precedent_is_excluded_from_case_fact_evidence(tmp_path):
    store = Store(str(tmp_path))
    case = store.add("s", "fattura.txt", "text/plain", b"Fattura insoluta di 8200 euro.", added=1)
    precedent = store.add("s", "precedente.txt", "text/plain", b"Altro processo: credito di 518 euro.", added=2)
    assert "8200" in store.evidence("s", frozenset({precedent["index"]}))
    assert "518" not in store.evidence("s", frozenset({precedent["index"]}))
    assert case["index"] != precedent["index"]


def test_a_case_file_from_before_the_numbers_is_brought_up(tmp_path):
    store = Store(str(tmp_path))
    _attach(store, "s", "decreto.txt", 0)
    path = store._dir("s") / "fascicolo.sqlite"
    db = sqlite3.connect(path)
    db.execute("ALTER TABLE docs DROP COLUMN removed")
    db.commit()
    db.close()

    _attach(store, "s", "perizia.txt", 1)
    store.delete("s", "decreto.txt")
    assert [(c["name"], c["index"]) for c in store.cards("s")] == [("perizia.txt", 2)]


def test_ocr_renders_a4_at_full_resolution_and_a_giant_page_within_the_pixel_bound():
    from paperagent_server.casefile.fascicolo import OCR_DPI, RENDER_MAX_PIXELS, ocr_scale
    assert ocr_scale(595, 842) == OCR_DPI / 72
    scale = ocr_scale(14400, 14400)
    assert (14400 * scale) ** 2 <= RENDER_MAX_PIXELS * 1.0001 and scale > 0
