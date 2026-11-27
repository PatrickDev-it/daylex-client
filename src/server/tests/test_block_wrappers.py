"""A block reaches the app with the text the call wrote in it, or the call is refused before it does.

Measured 2026-11-27: Gemma 4 12B wrote update_page and create_document blocks in update_block's shape
({"type": "table", "content": {"columns": ..., "rows": ...}}), the 9B wrote a document's pages as blocks of its first
page, and a table row as one list of strings. Each time the app read empty blocks, the call reported done and the
reply said the data was in the document. A wrapper and one row's cells are taken as what they hold; anything else the
app would read without its text is refused.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_runs import _run

from daylex_server.agent.checks import fix_call, review_call

PROMPT = "Crea una scheda con una tabella Campo e Valore: riferimento PRATICA-701-42; importo dichiarato 17000 euro."
COLUMNS = ["Campo", "Valore"]
ROWS = [["Riferimento", "PRATICA-701-42"], ["Importo dichiarato", "17000 euro"]]
TABLE = {"type": "table", "columns": COLUMNS, "rows": ROWS, "caption": "Dati"}


def _blocks(*blocks: dict) -> tuple[list[dict], list[str]]:
    args, notes = fix_call(PROMPT, None, "update_page", {"page": 1, "blocks": list(blocks)})
    return args["blocks"], notes


def test_the_fields_under_content_are_the_block():
    blocks, notes = _blocks({"type": "table", "content": {"columns": COLUMNS, "rows": ROWS, "caption": "Dati"}})
    assert blocks == [TABLE]
    assert notes == ['blocchi della pagina tolti da {"content": ...}']


def test_a_whole_block_under_content_is_the_block_with_the_fields_beside_it():
    blocks, _ = _blocks({"content": {"type": "heading", "text": "Scheda"}, "level": 1},
                        {"content": {"type": "paragraph", "text": "Scadenza: non determinabile"}, "type": "paragraph"},
                        {"content": TABLE, "page": 1, "title": "Scheda"})
    assert blocks == [{"level": 1, "type": "heading", "text": "Scheda"},
                      {"type": "paragraph", "text": "Scadenza: non determinabile"},
                      {"page": 1, "title": "Scheda", **TABLE}]


def test_a_block_under_block_is_still_the_block():
    blocks, notes = _blocks({"block": {"type": "paragraph", "text": "Scheda"}})
    assert blocks == [{"type": "paragraph", "text": "Scheda"}]
    assert notes == ['blocchi della pagina tolti da {"block": ...}']


def test_the_arguments_of_a_call_are_never_taken_for_a_wrapper():
    args = {"page": 1, "block": 2, "content": TABLE}
    assert fix_call(PROMPT, None, "update_block", args) == (args, [])
    inserted = {"page": 1, "position": 2, "block": {"block": TABLE}}
    assert fix_call(PROMPT, None, "insert_block", inserted)[0] == {"page": 1, "position": 2, "block": TABLE}


def test_the_cells_of_one_row_are_that_row():
    blocks, notes = _blocks({"type": "table", "columns": COLUMNS, "rows": ROWS[0]})
    assert blocks == [{"type": "table", "columns": COLUMNS, "rows": [ROWS[0]]}]
    assert notes == ["le celle della tabella scritte come una riga"]


@pytest.mark.parametrize(("name", "args"), [
    ("update_page", {"page": 1, "blocks": [{"type": "table", "headers": COLUMNS, "cells": ROWS}]}),
    # The 9B, privacy-extract: the pages of the document written as blocks of its first page.
    ("create_document", {"title": "Scheda", "pages": [{"blocks": [{"title": "Scheda", "blocks": [
        {"type": "paragraph", "text": "Riferimento PRATICA-701-42"}]}]}]}),
    ("create_document", {"title": "Scheda", "pages": [{"blocks": ["Riferimento PRATICA-701-42"]}]}),
    ("add_table", {"page": 1, "columns": COLUMNS, "rows": ["Riferimento", "PRATICA-701-42", "Importo"]}),
    ("update_block", {"page": 1, "block": 2, "content": {**TABLE, "rows": [ROWS[0], "Importo 17000 euro"]}}),
])
def test_a_block_the_app_would_read_without_its_text_is_refused(name, args):
    refused = review_call(PROMPT, None, [], name, args)
    assert refused and "l'app leggerebbe vuoto un blocco" in refused


def test_a_block_of_a_kind_the_app_does_not_know_is_refused():
    """fix13 Gemma 4, immobili-obligation_known: the paragraph's text swallowed into its type, applied seven times
    («Aggiornata la pagina 1») and refused four as a duplicate, until the run hit its step limit with the page empty."""
    garbled = {"page": 1, "title": "Scheda", "layout": "standard", "blocks": [
        {"level": 1, "text": "Scheda Interna di Verifica Tecnica Motore", "type": "heading"},
        {"type": "paragraph\",text:"}]}
    refused = review_call(PROMPT, None, [], "update_page", garbled)
    assert refused and "paragraph\",text:" in refused and "callout" in refused
    assert review_call(PROMPT, None, [], "insert_block", {"page": 1, "block": {"type": "Paragrafo", "text": "Nota"}})


def test_blocks_the_app_reads_whole_pass():
    # A row written blank is a row to fill, not text the app loses.
    for name, args in [("update_page", {"page": 1, "blocks": [{**TABLE, "rows": [*ROWS, ["", ""]]},
                                                              {"type": "image", "height": 120}]}),
                       ("add_table", {"page": 1, "columns": COLUMNS}),
                       ("update_block", {"page": 1, "block": 2, "content": TABLE})]:
        assert review_call(PROMPT, None, [], name, args) is None, name


FOOTER = ("Metti la carta intestata dello studio solo sulla prima pagina. In fondo a ogni pagina, a destra, il numero "
          "di pagina nel formato «pag. 1 di 3».")


def test_a_page_with_nothing_in_it_is_added_only_when_the_request_asks_for_a_blank_one():
    """27-11 run_evals carta_intestata: the 9B read «pag. 1 di 3» as three pages and added two with no blocks."""
    blank = {"page": {"layout": "standard", "blocks": []}, "position": 2}
    refused = review_call(FOOTER, None, [], "add_page", blank)
    assert refused and "{pagine}" in refused
    assert review_call("Aggiungi una pagina bianca prima degli allegati.", None, [], "add_page", blank) is None
    assert review_call(FOOTER, None, [], "add_page", {"page": {"title": "Allegati", "blocks": []}}) is None


def test_the_table_gemma_wrapped_reaches_the_app_with_its_rows(tmp_path: Path) -> None:
    page = {"title": "Scheda", "blocks": [{"type": "table", "content": {"columns": COLUMNS, "rows": ROWS}}]}
    events, _, _ = _run(tmp_path, PROMPT, [("tools", [("create_document", {"title": "Scheda", "pages": [page]})]),
                                           ("text", "La scheda è nell'editor.")])
    sent = [e["arguments"] for e in events if e["type"] == "tool_call" and e["name"] == "create_document"]
    assert sent and sent[0]["pages"][0]["blocks"][0]["rows"] == ROWS


def test_pages_written_as_blocks_never_reach_the_app_and_the_model_writes_them_again(tmp_path: Path) -> None:
    nested = {"title": "Scheda", "pages": [{"blocks": [{"title": "Scheda", "blocks": [TABLE]}]}]}
    events, _, model = _run(tmp_path, PROMPT, [("tools", [("create_document", nested)]),
                                               ("tools", [("create_document", {"title": "Scheda", "pages": [
                                                   {"title": "Scheda", "blocks": [TABLE]}]})]),
                                               ("text", "La scheda è nell'editor.")])
    sent = [e["arguments"] for e in events if e["type"] == "tool_call" and e["name"] == "create_document"]
    assert [page["blocks"] for args in sent for page in args["pages"]] == [[TABLE]]
    assert "l'app leggerebbe vuoto un blocco" in json.dumps(model.requests[1], ensure_ascii=False)
