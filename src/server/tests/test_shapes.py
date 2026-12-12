"""A style call in the shape its tool reads (agent/shapes.py): the calls the 9B and Spark-X2.5-4B wrote in the evals,
put in shape, pass every check of their scenario on docsim; a call already in shape is left as it is, and a field
nobody can place is left for the app to refuse by name."""

from __future__ import annotations

import copy
from typing import Any

from daylex_server.agent.runstate import Plan, RunState
from daylex_server.agent.shapes import shaped
from daylex_server.docsim import DocSim
from evals.scenarios import DIFFIDA, SCENARIOS, Run

SCENARIO = {s.key: s for s in SCENARIOS}


def _failed(key: str, calls: list[tuple[str, dict[str, Any]]]) -> list[str]:
    sim, run = DocSim(SCENARIO[key].document), Run(replies=[""])
    for name, arguments in calls:
        arguments, _ = shaped(name, arguments, SCENARIO[key].document)
        assert sim.execute(name, arguments)["ok"], (name, arguments)
        run.tools.append(name)
    return [label for label, check in SCENARIO[key].checks if not check(sim, run)]


# fix13 run_evals stile_documento: refused by the app («"font" non è un ruolo»), and the style never went on.
FLAT = {"styles": {"font": "Garamond", "size": 13, "line_height": 1.5, "margin_left": 3, "margin_right": 3,
                   "title_align": "center"}}


def test_style_fields_written_flat_go_where_set_style_reads_them() -> None:
    assert DocSim(DIFFIDA).execute("set_style", FLAT)["ok"] is False
    args, notes = shaped("set_style", FLAT, DIFFIDA)
    assert args == {"styles": {"body": {"font": "garamond", "size": 13, "lineHeight": 1.5},
                               "heading1": {"align": "center"}},
                    "page": {"margins": {"left": 3, "right": 3}}}
    assert len(notes) == 1 and "styles.line_height → styles.body.lineHeight" in notes[0]
    assert "styles.title_align → styles.heading1.align" in notes[0]
    assert _failed("stile_documento", [("set_style", FLAT)]) == []


def test_fields_outside_styles_and_a_role_named_otherwise_are_placed_too() -> None:
    loose = {"base": "legal", "fontSize": "13", "Line-Height": "1,5", "margins": 3, "orientation": "landscape",
             "Body": {"Font": "Times New Roman"}, "titleAlign": "center"}
    args, _ = shaped("set_style", loose, DIFFIDA)
    assert args == {"base": "legal", "styles": {"body": {"size": 13.0, "lineHeight": 1.5, "font": "times"},
                                                "heading1": {"align": "center"}},
                    "page": {"margins": {side: 3 for side in ("top", "right", "bottom", "left")},
                             "orientation": "landscape"}}
    assert DocSim(DIFFIDA).execute("set_style", args)["ok"]


def test_what_is_written_in_place_wins_over_a_stray_copy() -> None:
    both = {"styles": {"body": {"size": 12}, "size": 14}, "page": {"margins": {"left": 2}}, "margin_left": 4}
    args, _ = shaped("set_style", both, DIFFIDA)
    assert args["styles"] == {"body": {"size": 12}} and args["page"] == {"margins": {"left": 2}}


def test_the_title_is_the_role_of_the_documents_first_heading() -> None:
    second = copy.deepcopy(DIFFIDA)
    second["pages"][0]["blocks"][0]["level"] = 2
    assert shaped("set_style", {"styles": {"title_align": "center"}}, second)[0] == {
        "styles": {"heading2": {"align": "center"}}}
    assert shaped("set_style", {"styles": {"title_align": "center"}}, None)[0] == {
        "styles": {"heading1": {"align": "center"}}}


def test_a_call_in_shape_and_a_field_nobody_can_place_are_left_as_they_are() -> None:
    fine = {"styles": {"body": {"font": "garamond", "size": 13}}, "page": {"margins": {"left": 3}}}
    assert shaped("set_style", fine, DIFFIDA) == (fine, [])
    for reset in ({"styles": None, "size": 12}, {"page": None}):
        assert shaped("set_style", reset, DIFFIDA) == (reset, [])
    unknown = {"styles": {"colore": "rosso"}}
    assert shaped("set_style", unknown, DIFFIDA) == (unknown, [])
    assert "non è un ruolo" in DocSim(DIFFIDA).execute("set_style", unknown)["summary"]


def test_a_block_or_region_style_is_put_in_shape_field_by_field() -> None:
    args, notes = shaped("format_block", {"page": 1, "block": 2, "style": {"text_align": "Right", "Italic": True}})
    assert args == {"page": 1, "block": 2, "style": {"align": "right", "italic": True}} and notes
    assert DocSim(DIFFIDA).execute("format_block", args)["ok"]
    region = {"region": "footer", "right": "{pagina}", "style": {"font_size": 9}}
    assert shaped("set_header_footer", region)[0]["style"] == {"size": 9}


# r27 run_evals firma_a_destra: the style written as CSS writes it, the text as it was; told the block already said
# that, the 9B sent it twice more and gave up.
SIGNED = {"page": 1, "block": 9, "content": {"type": "paragraph", "text": "Milano, 22 aprile 2026 — Avv. Giulia Bianchi",
                                             "style": {"alignment": "right", "fontStyle": "italic"}}}


def test_a_block_written_with_its_style_has_the_style_in_shape_and_is_not_called_unchanged() -> None:
    from daylex_server.agent.checks import unchanged_block
    args, notes = shaped("update_block", SIGNED, DIFFIDA)
    assert args["content"]["style"] == {"align": "right", "italic": True}
    assert "content.style.fontStyle → content.style.italic" in notes[0]
    assert unchanged_block(DIFFIDA, [], args) is None
    assert _failed("firma_a_destra", [("update_block", SIGNED)]) == []
    page = {"page": {"title": "", "blocks": [{"type": "paragraph", "text": "x", "style": {"font-weight": "bold",
                                                                                       "textDecoration": "none"}}]}}
    assert shaped("add_page", page)[0]["page"]["blocks"][0]["style"] == {"bold": True, "underline": False}
    # A field nobody can place is the app's to name: the call is not called a no-op for it.
    unread = {**SIGNED, "content": {**SIGNED["content"], "style": {"textIndent": 2}}}
    assert shaped("update_block", unread, DIFFIDA) == (unread, [])
    assert unchanged_block(DIFFIDA, [], unread) is None
    assert "textIndent" in DocSim(DIFFIDA).execute("update_block", unread)["summary"]


LETTERHEAD = ("set_header_footer", {"region": "firstHeader", "line": True, "center": (
    "**Studio Legale Bianchi**\nVia Larga 8, 20122 Milano\nPEC giulia.bianchi@milano.pecavvocati.it · tel. 02 7654321")})


def test_a_page_number_written_as_a_figure_in_a_region_is_the_placeholder() -> None:
    # fix13 run_evals carta_intestata: the 9B wrote the figure of each page into the footer every page repeats.
    args, notes = shaped("set_header_footer", {"region": "footer", "right": "pag. 2 di 3", "saveAsDefault": False})
    assert args == {"region": "footer", "right": "pag. {pagina} di {pagine}", "saveAsDefault": False}
    assert notes == ["numero di pagina scritto con i segnaposto: «pag. 2 di 3» → «pag. {pagina} di {pagine}»"]
    for written, placed in (("Pagina 3", "Pagina {pagina}"), ("Pag.1/4", "Pag.{pagina}/{pagine}"),
                            ("pag. {pagina} di 3", "pag. {pagina} di {pagine}"), ("{titolo} · pag 2", "{titolo} · pag {pagina}"),
                            ("Pagine 1-3 del fascicolo", "Pagine 1-3 del fascicolo")):
        assert shaped("set_header_footer", {"region": "header", "left": written})[0]["left"] == placed
    assert _failed("carta_intestata", [LETTERHEAD, ("set_header_footer", {"region": "footer", "right": "pag. 1 di 3"})]) == []


def test_only_a_region_has_its_page_number_rewritten() -> None:
    block = {"page": 1, "position": 2, "block": {"type": "paragraph", "text": "Si veda pag. 2 di 3 del contratto."}}
    assert shaped("insert_block", block) == (block, [])


def test_the_server_puts_the_call_in_shape_before_the_app_sees_it() -> None:
    from daylex_server.agent.dispatch import _fixed
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], document=DIFFIDA)
    args, notes, _ = _fixed(plan, RunState(messages=[]), "set_style", FLAT)
    assert args["styles"]["body"]["font"] == "garamond" and any("styles.body" in note for note in notes)


def test_the_short_pages_of_a_new_document_are_one_page() -> None:
    """task_bench parere_recesso (rfc/115): 227 words on four sheets, one per section, each section's heading as its
    page's title, which no sheet shows."""
    from daylex_server.agent.dispatch import PAGE_FILL, _fixed

    def page(title: str, words: int, **more: Any) -> dict[str, Any]:
        return {"title": title, "layout": "standard", "blocks": [{"type": "paragraph", "text": "parola " * words}], **more}

    def fixed(pages: list[dict[str, Any]], state: RunState | None = None) -> tuple[list[dict[str, Any]], list[str]]:
        plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[])
        args, notes, _ = _fixed(plan, state or RunState(messages=[]), "create_document", {"title": "Parere", "pages": pages})
        return args["pages"], notes

    pages, notes = fixed([page("1. Quesito", 29), page("2. Fatti", 43), page("3. Analisi", 46), page("4. Conclusioni", 109)])
    assert len(pages) == 1 and pages[0]["title"] == "1. Quesito" and any("1 pagina" in note for note in notes)
    assert [b["text"] for b in pages[0]["blocks"] if b["type"] == "heading"] == [
        "1. Quesito", "2. Fatti", "3. Analisi", "4. Conclusioni"]
    assert sum(len(b["text"].split()) for b in pages[0]["blocks"] if b["type"] == "paragraph") == 227
    # A page that fills its sheet stays; so do a cover and the page after it, and a part that has its heading keeps it.
    long = [page("Fatto", PAGE_FILL - 100), page("Diritto", PAGE_FILL - 100), page("Conclusioni", 60)]
    pages, _ = fixed(long)
    assert [p["title"] for p in pages] == ["Fatto", "Diritto"] and pages[0] == long[0]
    assert [b["type"] for b in pages[1]["blocks"]] == ["heading", "paragraph", "heading", "paragraph"]
    cover = [page("Parere", 10, layout="cover"), page("Testo", 50)]
    assert fixed(cover) == (cover, [])
    headed = {"title": "Chiusura", "blocks": [{"type": "heading", "text": "Conclusioni", "level": 2}]}
    pages, _ = fixed([page("", 20), headed])
    assert [b.get("text", "").strip() for b in pages[0]["blocks"]] == [("parola " * 20).strip(), "Conclusioni"]
    # A call cut at the output limit goes on by the page numbers the model was told.
    assert len(fixed([page("A", 10), page("B", 10)], RunState(messages=[], split=True))[0]) == 2
