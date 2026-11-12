"""What survives of the model's case analysis: only links whose elements are found in the case file (or norms in
the library), with no date, amount or computation the case does not give.

Risk-based (2026-11-11 audit): before this file the tests reached 18 of the 38 branches of validate_analysis;
norms, the degree of a link, duplicate ids, relocated quotes and the parties were not exercised.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from paperagent_server.analysis import validate_analysis
from paperagent_server.legal import build
from paperagent_server.legal.library import Library

PAGES = [(1, "contratto.txt", 1, "Le parti hanno firmato il contratto di fornitura per 12.000,00 €."),
         (1, "contratto.txt", 2, "Il pagamento è dovuto entro sessanta giorni dalla consegna."),
         (2, "lettera.txt", 1, "La controparte contesta la consegna della merce."),
         (3, "verbale.txt", 1, "Il fornitore ha consegnato la merce il 10/03/2026.")]


@pytest.fixture
def library(tmp_path: Path) -> Library:
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) "
                     "VALUES('c.c.', 'Codice civile', 'urn', '', '', 1942, 1, 'normattiva-api')").lastrowid
    db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '1453', 'Art. 1453', "
               "'Risolubilità del contratto per inadempimento', 'Nei contratti con prestazioni corrispettive, "
               "quando uno dei contraenti non adempie le sue obbligazioni, l''altro può a sua scelta chiedere "
               "l''adempimento o la risoluzione del contratto.')", (act,))
    db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '1218', 'Art. 1218', "
               "'Responsabilità del debitore', 'Il debitore che non esegue esattamente la prestazione dovuta è "
               "tenuto al risarcimento del danno.')", (act,))
    db.commit()
    db.close()
    return Library(path)


def _fact(doc: int, page: int, text: str) -> dict[str, Any]:
    return {"tipo": "fatto", "doc": doc, "pagina": page, "testo": text}


def _link(link_id: str, *elements: dict[str, Any], degree: int = 1, reasoning: str = "Collegamento.") -> dict:
    return {"id": link_id, "grado": degree, "titolo": "Consegna", "elementi": list(elements),
            "ragionamento": reasoning, "effetto": "favorevole"}


def _analysis(*links: dict, norms: list[dict] | None = None, parties: dict | None = None,
              strategies: list[dict] | None = None) -> dict[str, Any]:
    return {"parti": parties or {}, "collegamenti": list(links), "strategie": strategies or [], "norme": norms or []}


CONTRACT = _fact(1, 1, "contratto di fornitura")
LETTER = _fact(2, 1, "contesta la consegna della merce")
DELIVERY = _fact(3, 1, "ha consegnato la merce il 10/03/2026")
NORM = {"tipo": "norma", "testo": "art. 1453 c.c."}


def test_a_norm_element_counts_only_when_the_library_holds_it(library: Library) -> None:
    data = _analysis(_link("C1", CONTRACT, NORM))
    kept = validate_analysis(data, PAGES, "", library)["links"]
    assert [e["kind"] for e in kept[0]["elements"]] == ["fact", "norm"]
    assert kept[0]["elements"][1]["rubrica"] == "Risolubilità del contratto per inadempimento"
    # Without the library the norm cannot be shown: one element is not a link.
    assert validate_analysis(data, PAGES, "", None)["links"] == []


def test_a_link_of_norms_alone_is_dropped(library: Library) -> None:
    other = {"tipo": "norma", "testo": "art. 1218 c.c."}
    result = validate_analysis(_analysis(_link("C1", NORM, other)), PAGES, "", library)
    assert result["links"] == [] and result["dropped"] == ["Collegamento 1: elementi non trovati negli atti"]


def test_a_quote_on_another_page_moves_to_the_page_it_is_on() -> None:
    misplaced = _fact(1, 1, "entro sessanta giorni dalla consegna")
    elements = validate_analysis(_analysis(_link("C1", misplaced, LETTER)), PAGES, "", None)["links"][0]["elements"]
    assert (elements[0]["doc"], elements[0]["page"]) == (1, 2)


def test_an_invented_figure_in_the_reasoning_drops_the_link() -> None:
    data = _analysis(_link("C1", CONTRACT, LETTER, reasoning="Il credito residuo è di 99.000,00 €."))
    result = validate_analysis(data, PAGES, "", None)
    assert result["links"] == [] and "senza riscontro" in result["dropped"][0]
    # A figure the case gives passes.
    data = _analysis(_link("C1", CONTRACT, LETTER, reasoning="Il contratto vale 12.000,00 €."))
    assert len(validate_analysis(data, PAGES, "", None)["links"]) == 1


def test_a_hidden_link_needs_three_elements() -> None:
    two = validate_analysis(_analysis(_link("C1", CONTRACT, LETTER, degree=3)), PAGES, "", None)["links"]
    three = validate_analysis(_analysis(_link("C1", CONTRACT, LETTER, DELIVERY, degree=3)), PAGES, "", None)["links"]
    assert two[0]["degree"] == 2 and three[0]["degree"] == 3


def test_repeated_ids_are_made_unique_and_strategies_follow_the_valid_ones() -> None:
    strategy = {"parte": "assistito", "tipo": "difesa", "titolo": "Consegna provata", "mossa": "Produrre il verbale.",
                "collegamenti": ["C1", "C9"], "contromossa": ""}
    data = _analysis(_link("C1", CONTRACT, LETTER), _link("C1", LETTER, DELIVERY), strategies=[strategy])
    result = validate_analysis(data, PAGES, "", None)
    assert [link["id"] for link in result["links"]] == ["C1", "C2"]
    assert result["strategies"][0]["links"] == ["C1"]
    lost = {**strategy, "collegamenti": ["C9"]}
    assert validate_analysis(_analysis(_link("C1", CONTRACT, LETTER), strategies=[lost]), PAGES, "", None)["strategies"] == []


def test_norm_rows_come_from_the_library_once_and_without_invented_figures(library: Library) -> None:
    good = {"norma": "art. 1453 c.c.", "sintesi": "Risoluzione per inadempimento.", "collegamento": "La merce.",
            "perche": "Il fornitore non ha consegnato.", "pertinenza": "alta"}
    invented = {**good, "perche": "Il danno è di 50.000,00 €."}
    result = validate_analysis(_analysis(norms=[good, dict(good), {"norma": "art. 9999 c.c."}]), PAGES, "", library)
    assert [n["ref"] for n in result["norms"]] == [result["norms"][0]["ref"]] and len(result["norms"]) == 1
    dropped = validate_analysis(_analysis(norms=[invented]), PAGES, "", library)
    assert dropped["norms"] == [] and dropped["dropped"] == ["Norma: date, importi o calcoli della spiegazione senza riscontro"]
    assert validate_analysis(_analysis(norms=[good]), PAGES, "", None)["norms"] == []


def test_a_party_with_an_invented_figure_is_left_blank() -> None:
    parties = {"assistito": "Fornitore Alfa S.r.l.", "controparte": "Cliente Beta, debitore di 77.000,00 €"}
    checked = validate_analysis(_analysis(parties=parties), PAGES, "", None)["parties"]
    assert checked == {"client": "Fornitore Alfa S.r.l.", "opponent": ""}
