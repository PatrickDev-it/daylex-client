"""The style scenarios of the evals (rfc/055) judge what docsim made of the calls: the calls a lawyer's request wants
pass every check, a letterhead on every page or a text rewritten to style it fails the check that names it. The
long-drafting scenario judges a run the same way: a report cut short by the step limit fails where it stopped."""

from __future__ import annotations

from typing import Any

from daylex_server.docsim import DocSim
from evals.scenarios import DIFFIDA, SCENARIOS, Run

SCENARIO = {s.key: s for s in SCENARIOS}


def _failed(key: str, calls: list[tuple[str, dict[str, Any]]], reply: str = "") -> list[str]:
    sim = DocSim(SCENARIO[key].document)
    run = Run(replies=[reply])
    for name, arguments in calls:
        assert sim.execute(name, arguments)["ok"], (name, arguments)
        run.tools.append(name)
    return [label for label, check in SCENARIO[key].checks if not check(sim, run)]


LETTERHEAD = ("set_header_footer", {"region": "firstHeader", "line": True, "center": (
    "**Studio Legale Bianchi**\nVia Larga 8, 20122 Milano\nPEC giulia.bianchi@milano.pecavvocati.it · tel. 02 7654321")})
NUMBERS = ("set_header_footer", {"region": "footer", "left": "", "right": "pag. {pagina} di {pagine}"})


def test_a_letterhead_on_the_first_page_and_numbers_on_every_page_pass() -> None:
    assert _failed("carta_intestata", [LETTERHEAD, NUMBERS]) == []


def test_a_letterhead_on_every_page_or_numbers_on_the_left_fail() -> None:
    # Page 1 repeats a header it has none of its own for, so only the other pages are wrong.
    everywhere = ("set_header_footer", {**LETTERHEAD[1], "region": "header"})
    assert _failed("carta_intestata", [everywhere, NUMBERS]) == ["header does not show «Via Larga»"]
    left = ("set_header_footer", {"region": "footer", "left": "pag. {pagina} di {pagine}", "right": ""})
    assert _failed("carta_intestata", [LETTERHEAD, left]) == [
        "footer (right) shows ('{pagina}', '{pagine}')", "firstFooter (right) shows ('{pagina}', '{pagine}')"]


def test_a_first_footer_of_its_own_must_number_the_first_page_too() -> None:
    bare = ("set_header_footer", {"region": "firstFooter", "remove": True})
    assert _failed("carta_intestata", [LETTERHEAD, NUMBERS, bare]) == [
        "firstFooter (right) shows ('{pagina}', '{pagine}')"]


def test_the_letterhead_written_into_the_text_fails() -> None:
    into_text = ("insert_block", {"page": 1, "position": 1, "block": {"type": "paragraph", "text": "Via Larga 8"}})
    assert "the text of every block unchanged" in _failed("carta_intestata", [into_text, NUMBERS])


GARAMOND = {"font": "garamond", "size": 13, "lineHeight": 1.5}


def test_the_style_asked_for_passes_on_either_base() -> None:
    report = ("set_style", {"page": {"margins": {"left": 3, "right": 3}},
                            "styles": {"body": GARAMOND, "heading1": {"align": "center"}}})
    assert _failed("stile_documento", [report]) == []
    # The legal base already sets 1.5 and a centred title; the document says only the rest.
    legal = ("set_style", {"base": "legal", "page": {"margins": {"left": 3.0, "right": 3.0}},
                           "styles": {"body": {"font": "garamond", "size": 13}}})
    assert _failed("stile_documento", [legal]) == []


def test_a_style_short_of_the_request_fails_where_it_falls_short() -> None:
    body = ("set_style", {"page": {"margins": {"left": 3}}, "styles": {"body": GARAMOND}})
    assert _failed("stile_documento", [body]) == ["left and right margins 3 cm", "the first heading has align center"]
    one_block = ("format_block", {"page": 1, "block": 2, "style": GARAMOND})
    failed = _failed("stile_documento", [one_block])
    assert "used set_style" in failed and "every paragraph has font garamond" in failed


def test_the_signature_styled_as_asked_passes_a_field_lost_or_one_unasked_fails() -> None:
    asked = {"align": "right", "italic": True}
    assert _failed("firma_a_destra", [("format_block", {"page": 1, "block": 9, "style": asked})]) == []
    # What the grammar of a schema with declared fields let the model write: align, then no italic but a border.
    lost = ("format_block", {"page": 1, "block": 9, "style": {"align": "right", "border": "left"}})
    assert _failed("firma_a_destra", [lost]) == ["only the last paragraph styled, {'align': 'right', 'italic': True}"]
    elsewhere = [("format_block", {"page": 1, "block": n, "style": asked}) for n in (8, 9)]
    assert _failed("firma_a_destra", elsewhere) == ["only the last paragraph styled, {'align': 'right', 'italic': True}"]


def test_the_scenarios_start_from_the_diffida_as_saved_before_rfc055() -> None:
    assert SCENARIO["carta_intestata"].document is DIFFIDA is SCENARIO["stile_documento"].document
    assert SCENARIO["firma_a_destra"].document is DIFFIDA
    assert DocSim(DIFFIDA).doc["theme"]["base"] == "report"


TOPICS = {"Recesso": "art. 1373 c.c.", "Penale": "art. 1382 c.c.", "Garanzia per vizi": "art. 1490 c.c.",
          "Risoluzione": "art. 1453 c.c.", "Interessi moratori": "D.Lgs. 231/2002", "Foro competente": "art. 20 c.p.c."}


def _report(topics: dict[str, str]) -> tuple[str, dict[str, Any]]:
    return ("create_document", {"title": "Relazione per Alfa S.r.l.", "pages": [
        {"title": topic, "blocks": [{"type": "heading1", "text": topic},
                                    {"type": "paragraph", "text": f"La disciplina applicabile è quella dell'{law}."}]}
        for topic, law in topics.items()]})


def test_a_long_report_finished_passes_one_cut_by_the_step_limit_fails_where_it_stopped() -> None:
    assert _failed("relazione_sei_temi", [_report(TOPICS)], "Ho redatto la relazione in sei pagine.") == []
    five = dict(list(TOPICS.items())[:5])
    assert _failed("relazione_sei_temi", [_report(five)], "Ho raggiunto il limite di passaggi prima di finire.") == [
        "at least 6 pages", "contains «c.p.c.»", "reply does not mention «limite di passaggi»"]
