"""rfc/047: a page of the document repeated for each row of a case-file table, the cells copied by the server.
Every name, code and date below is made up."""
import json
from pathlib import Path
from typing import Any

import pytest
from test_runs import _para, _run

from daylex_server.agent.gates import Kind
from daylex_server.agent.series import expand, labelled_arguments, labelled_order
from daylex_server.casefile.fascicolo import Store
from daylex_server.casefile.formats import docx_tables as tables
from daylex_server.casefile.formats import read_docx
from daylex_server.docsim import DocSim
from evals.table_fill_e2e import DOCX, HEADER, ROWS, VARIANTS, Variant, page_text
from evals.table_fill_e2e import docx as _docx

TEMPLATE = {"metadata": {"title": "Diffide"}, "pages": [{"title": "Diffida a NOME", "blocks": [
    _para("Spett.le NOME, codice fiscale CODICE, nato il DATA."),
    _para("Con la presente vi diffidiamo dal proseguire nella condotta contestata.")]}]}
FIELDS = [{"testo": "NOME", "colonna": "Nome e cognome"}, {"testo": "CODICE", "colonna": "2"},
          {"testo": "DATA", "colonna": "data di nascita"}]
FILL = {"allegato": "elenco.docx", "pagina": 1, "campi": FIELDS}
PROMPT = "Ripeti la pagina 1 per ogni persona della tabella in elenco.docx."


@pytest.mark.parametrize("variant", VARIANTS[:3], ids=lambda v: v.name)
def test_named_fields_reach_the_editor_without_regenerating_rows(tmp_path, variant):
    Store(str(tmp_path / "f")).add("s1", "elenco.docx", DOCX, _docx(variant.table))
    events, log, _ = _run(tmp_path, variant.prompt, [], variant.document(), table_fill=True)
    sim = DocSim(variant.document())
    for event in events:
        if event["type"] == "tool_call":
            assert sim.execute(event["name"], event["arguments"])["ok"]
    assert log["outcome"] == "done"
    assert [page_text(p) for p in sim.doc["pages"]] == [variant.expected(row) for row in variant.data]


def test_bulk_binding_defers_subsets_conditions_and_ambiguous_sources():
    variant = VARIANTS[0]
    order = labelled_order(variant.prompt)
    for source in ([variant.table, variant.table], [[HEADER, HEADER, *ROWS]], [[HEADER, *ROWS, []]]):
        assert labelled_arguments(order, variant.document(), source) is None
    for fields in ("nome", "nome, codice fiscale e data di nascita solo se maggiorenne"):
        restricted = labelled_order(PROMPT[:-1] + ", con " + fields + ".")
        assert labelled_arguments(restricted, variant.document(), [variant.table]) is None
    assert labelled_order("Non " + PROMPT) is None
    assert labelled_order("Spiega come " + PROMPT) is None


def _fill(tmp_path: Path, script: list[tuple[Any, ...]], rows: list[list[str]], **settings: Any
          ) -> tuple[list[dict[str, Any]], dict[str, Any], Any, dict[str, Any]]:
    """A run with elenco.docx in the case file; the document the app ends with, replayed from the calls it ran."""
    Store(str(tmp_path / "f")).add("s1", "elenco.docx", DOCX, _docx(rows))
    events, log, model = _run(tmp_path, PROMPT, script, json.loads(json.dumps(TEMPLATE)), **settings)
    app = DocSim(json.loads(json.dumps(TEMPLATE)))
    for event in events:
        if event["type"] == "tool_call":
            assert app.execute(event["name"], event["arguments"])["ok"]
    return events, log, model, app.doc


@pytest.mark.parametrize("edit_scope", [False, True])
def test_37_rows_become_37_pages_with_every_cell_copied_exactly(tmp_path: Path, edit_scope: bool) -> None:
    script = [("tools", [("compila_da_tabella", FILL)]), ("text", "Ho preparato una diffida per ogni persona.")]
    events, log, model, doc = _fill(tmp_path, script, [HEADER, *ROWS], table_fill=True, edit_scope=edit_scope)
    assert "compila_da_tabella" in model.tools[0]
    assert "refused" not in log and log["tableFill"] == {"rows": 37, "pages": 37, "skipped": 0, "empty": 0}
    assert len(doc["pages"]) == 37
    for page, (name, code, born) in zip(doc["pages"], ROWS, strict=True):
        assert page_text(page) == (f"Diffida a {name}\nSpett.le {name}, codice fiscale {code}, nato il {born}.\n"
                                    "Con la presente vi diffidiamo dal proseguire nella condotta contestata.")
    assert len({p["id"] for p in doc["pages"]}) == 37
    told = next(m["content"] for m in model.requests[1] if m["role"] == "tool")
    assert "37 pagine compilate" in told and "pagine 1-37" in told
    assert not any(cell in told for row in ROWS for cell in row)
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_page"] + ["add_page"] * 36


def test_off_the_model_never_reads_the_tool_and_a_call_to_it_is_unknown(tmp_path: Path) -> None:
    script = [("tools", [("compila_da_tabella", FILL)]), ("text", "Non posso.")]
    events, log, model, doc = _fill(tmp_path, script, [HEADER, *ROWS])
    assert "compila_da_tabella" not in model.tools[0]
    assert log["refused"] == {Kind.UNKNOWN_TOOL: 1} and "tableFill" not in log
    assert not [e for e in events if e["type"] == "tool_call"]
    assert [page_text(p) for p in doc["pages"]] == [page_text(p) for p in DocSim(TEMPLATE).doc["pages"]]


def test_a_page_a_gate_refuses_stops_the_whole_series_before_the_app(tmp_path: Path) -> None:
    english = {"title": "Notice to NOME", "blocks": [_para("Dear NOME, we hereby give you formal notice that the "
                                                           "contract has been terminated and payment is now due.")]}
    TEMPLATE_EN = {"metadata": {"title": "Notices"}, "pages": [english]}
    Store(str(tmp_path / "f")).add("s1", "elenco.docx", "application/octet-stream", _docx([HEADER, *ROWS]))
    fill = {**FILL, "campi": FIELDS[:1]}
    events, log, model = _run(tmp_path, PROMPT, [("tools", [("compila_da_tabella", fill)]), ("text", "No.")],
                              TEMPLATE_EN, table_fill=True)
    assert not [e for e in events if e["type"] == "tool_call"]
    told = next(m["content"] for m in model.requests[1] if m["role"] == "tool")
    assert "Riga 1 della tabella" in told and log["refused"] == {Kind.LANGUAGE: 1}


def test_merged_blank_and_empty_cells_are_counted_and_never_guessed() -> None:
    doc = DocSim(json.loads(json.dumps(TEMPLATE))).doc
    table = [["Ricorrenti", "", ""], HEADER, ROWS[0], ["", "", ""], ["Cella unita", "x"], [ROWS[3][0], "", ROWS[3][2]]]
    fill = expand(doc, {**FILL, "intestazione": 2, "mantieni_modello": True}, "elenco.docx", [table])
    assert not isinstance(fill, str)
    assert fill.rows == [1, 4] and fill.skipped == [2, 3] and fill.first == 2
    assert fill.empty == {"NOME": 0, "CODICE": 1, "DATA": 0}
    assert [(name, args["position"]) for name, args in fill.calls] == [("add_page", 2), ("add_page", 3)]
    assert fill.calls[1][1]["page"]["blocks"][0]["text"] == f"Spett.le {ROWS[3][0]}, codice fiscale , nato il {ROWS[3][2]}."
    assert "Righe saltate perché vuote o con celle unite: 2-3" in fill.summary(2)["summary"]
    part = expand(doc, {**FILL, "righe": "1-36"}, "elenco.docx", [[HEADER, *ROWS]])
    assert not isinstance(part, str) and "righe dati 1-36 di 37" in part.summary(36)["summary"]
    assert "La tabella ha 37 righe di dati: la riga 37 non è in «righe» e non è stata copiata." in part.summary(36)[
        "summary"]
    middle = expand(doc, {**FILL, "righe": "2-30"}, "elenco.docx", [[HEADER, *ROWS]])
    assert not isinstance(middle, str) and "le righe 1, 31-37 non sono in «righe»" in middle.summary(29)["summary"]
    whole = expand(doc, FILL, "elenco.docx", [[HEADER, *ROWS]])
    assert not isinstance(whole, str) and "«righe»" not in whole.summary(37)["summary"]


def test_one_pass_a_value_holding_another_field_s_text_stays() -> None:
    doc = {"pages": [{"title": "", "blocks": [_para("A NOME, figlio di PADRE NOME.")]}]}
    fill = expand(doc, {"pagina": 1, "campi": [{"testo": "NOME", "colonna": "1"}, {"testo": "PADRE NOME", "colonna": "2"}]},
                  "elenco.docx", [[["Nome", "Padre"], ["NOME PADRE", "Ugo"]]])
    assert not isinstance(fill, str)
    assert fill.calls[0][1]["blocks"][0]["text"] == "A NOME PADRE, figlio di Ugo."


def test_a_blank_that_repeats_is_refused_since_every_copy_of_it_would_get_one_value() -> None:
    table = [HEADER, *ROWS]
    blanks = {"pages": [{"title": "Diffida", "blocks": [_para("Spett.le ____, codice fiscale ____, nato il ____.")]}]}
    told = expand(blanks, {"pagina": 1, "campi": [{"testo": "____", "colonna": "1"}]}, "elenco.docx", [table])
    assert isinstance(told, str) and "compare 3 volte" in told and "modifica prima la pagina" in told
    once = {"pages": [{"title": "Diffida", "blocks": [_para("Spett.le ____, codice fiscale [cf].")]}]}
    fields = [{"testo": "____", "colonna": "1"}, {"testo": "[cf]", "colonna": "2"}]
    fill = expand(once, {"pagina": 1, "campi": fields}, "elenco.docx", [table])
    assert not isinstance(fill, str)
    assert fill.calls[0][1]["blocks"][0]["text"] == f"Spett.le {ROWS[0][0]}, codice fiscale {ROWS[0][1]}."


def test_a_blank_is_filled_among_its_words_and_one_no_field_covers_is_named_before_any_page() -> None:
    table = [HEADER, *ROWS]
    name, code, born = ROWS[0]
    blanks = {"pages": [{"title": "Diffida a ____",
                         "blocks": [_para("Spett.le ____, codice fiscale ____, nato il ____."), _para("Firma ______")]}]}
    fields = [{"testo": "Spett.le ____", "colonna": "1"}, {"testo": "codice fiscale ____", "colonna": "2"},
              {"testo": "nato il ____", "colonna": "3"}]
    whole = [{"testo": "Spett.le ____, codice fiscale ____, nato il ____.", "colonna": "1"}]
    told = expand(blanks, {"pagina": 1, "campi": whole}, "elenco.docx", [table])
    assert isinstance(told, str) and "contiene 3 spazi da riempire" in told and "«codice fiscale ____»" in told
    told = expand(blanks, {"pagina": 1, "campi": fields}, "elenco.docx", [table])
    assert isinstance(told, str) and "resterebbero 2 spazi da riempire senza un campo: «Diffida a ____»; «Firma ______»" in told
    assert "lascia_vuoti: true" in told
    fields = [{"testo": "Diffida a ____", "colonna": "1"}, *fields]
    told = expand(blanks, {"pagina": 1, "campi": fields}, "elenco.docx", [table])
    assert isinstance(told, str) and "resterebbe uno spazio da riempire senza un campo: «Firma ______»" in told
    fill = expand(blanks, {"pagina": 1, "campi": fields, "lascia_vuoti": True}, "elenco.docx", [table])
    assert not isinstance(fill, str)
    page = fill.calls[0][1]
    assert page["title"] == f"Diffida a {name}" and [b["text"] for b in page["blocks"]] == [
        f"Spett.le {name}, codice fiscale {code}, nato il {born}.", "Firma ______"]


def test_a_field_naming_one_column_and_sent_to_another_is_refused_and_words_around_a_placeholder_stay() -> None:
    table = [HEADER, *ROWS]
    name, code, born = ROWS[0]
    doc = {"pages": [{"title": "Diffida", "blocks": [_para("Spett.le [nome e cognome], c.f. [codice fiscale], "
                                                           "nato il [data di nascita], [nome] [cognome].")]}]}
    swapped = [{"testo": "[codice fiscale]", "colonna": "3"}, {"testo": "[data di nascita]", "colonna": "2"}]
    told = expand(doc, {"pagina": 1, "campi": swapped, "lascia_vuoti": True}, "elenco.docx", [table])
    assert isinstance(told, str) and "«[codice fiscale]» nomina la colonna 2, ma il campo lo manda alla colonna 3" in told
    fields = [{"testo": "Spett.le [nome e cognome]", "colonna": "Nome e cognome"},
              {"testo": "c.f. [codice fiscale]", "colonna": "2"}, {"testo": "[data di nascita]", "colonna": "3"},
              {"testo": "[nome] [cognome]", "colonna": "1"}]
    fill = expand(doc, {"pagina": 1, "campi": fields}, "elenco.docx", [table])
    assert not isinstance(fill, str)
    assert fill.calls[0][1]["blocks"][0]["text"] == f"Spett.le {name}, c.f. {code}, nato il {born}, {name}."



def test_a_sentence_of_placeholders_is_refused_and_one_naming_a_column_left_without_a_field_is_named() -> None:
    table = [HEADER, *ROWS]
    name, code, born = ROWS[0]
    doc = {"pages": [{"title": "Diffida a [nome e cognome]", "blocks": [_para(
        "Spett.le [nome e cognome], codice fiscale [codice fiscale], nato il [data di nascita].")]}]}
    whole = [{"testo": "Spett.le [nome e cognome], codice fiscale [codice fiscale], nato il [data di nascita].",
              "colonna": "1"}]
    told = expand(doc, {"pagina": 1, "campi": whole}, "elenco.docx", [table])
    assert isinstance(told, str) and "contiene 3 spazi da riempire" in told
    words = [{"testo": "Spett.le [nome e cognome]", "colonna": "1"},
             {"testo": "codice fiscale [codice fiscale]", "colonna": "2"},
             {"testo": "nato il [data di nascita]", "colonna": "3"}]
    told = expand(doc, {"pagina": 1, "campi": words}, "elenco.docx", [table])
    assert isinstance(told, str) and "uno spazio da riempire senza un campo: «Diffida a [nome e cognome]»" in told
    plain = [{"testo": "[nome e cognome]", "colonna": "1"}, {"testo": "[codice fiscale]", "colonna": "2"},
             {"testo": "[data di nascita]", "colonna": "3"}]
    fill = expand(doc, {"pagina": 1, "campi": plain}, "elenco.docx", [table])
    assert not isinstance(fill, str)
    assert fill.calls[0][1]["title"] == f"Diffida a {name}"
    assert fill.calls[0][1]["blocks"][0]["text"] == f"Spett.le {name}, codice fiscale {code}, nato il {born}."

def test_what_does_not_fit_the_table_or_the_page_is_sent_back_with_why() -> None:
    doc = DocSim(json.loads(json.dumps(TEMPLATE))).doc
    table = [HEADER, *ROWS]
    sent = {**FILL, "campi": [{"testo": "COGNOME", "colonna": "1"}]}
    assert "«COGNOME» non compare nella pagina 1" in expand(doc, sent, "elenco.docx", [table])
    sent = {**FILL, "campi": [{"testo": "NOME", "colonna": "Indirizzo"}]}
    assert "Colonne: 1 «Nome e cognome», 2 «Codice fiscale», 3 «Data di nascita»" in expand(doc, sent, "elenco.docx",
                                                                                             [table])
    assert "tabella deve essere un numero da 1 a 1" in expand(doc, {**FILL, "tabella": 2}, "elenco.docx", [table])
    assert "37 righe di dati" in expand(doc, {**FILL, "righe": "30-40"}, "elenco.docx", [table])
    assert "non ha tabelle leggibili" in expand(doc, FILL, "perizia.pdf", [])
    assert "nessun documento è aperto" in expand(None, FILL, "elenco.docx", [table])
    titled = [["Ricorrenti - ricorso collettivo"], HEADER, *ROWS]
    for head in (0, 1):
        told = expand(doc, {**FILL, "intestazione": head}, "elenco.docx", [titled])
        assert isinstance(told, str) and "«Nome e cognome» è nella riga 2 della tabella: manda intestazione 2" in told
    assert not isinstance(expand(doc, {**FILL, "intestazione": 2}, "elenco.docx", [titled]), str)
    many = [HEADER] + [ROWS[0]] * 250
    assert "al massimo 200 righe" in expand(doc, FILL, "elenco.docx", [many])


def test_the_tables_are_the_ones_the_case_file_reads() -> None:
    data = _docx([HEADER, *ROWS])
    text = read_docx(data).text
    assert tables(data) == [[HEADER, *ROWS]]
    assert "[Tabella]\n" + "\n".join(" | ".join(r) for r in [HEADER, *ROWS]) in text


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.name)
def test_the_eval_s_expected_pages_are_what_the_expansion_writes(variant: Variant) -> None:
    sim = DocSim(variant.document())
    fields = [{"testo": variant.shown[k], "colonna": i} for i, k in enumerate(("nome", "codice", "data"), 1)]
    fill = expand(sim.doc, {"pagina": 1, "campi": fields, "intestazione": variant.header}, "elenco.docx",
                  tables(_docx(variant.table)))
    if variant.name == "spazi_vuoti":
        assert isinstance(fill, str) and "spazio vuoto non dice quale dato" in fill and "parole vicine" in fill
        blank = variant.shown["nome"]
        fields = [{"testo": f"{words} {blank}", "colonna": column} for words, column in
                  (("Diffida a", 1), ("Spett.le", 1), ("codice fiscale", 2), ("nato il", 3))]
        fill = expand(sim.doc, {"pagina": 1, "campi": fields}, "elenco.docx", tables(_docx(variant.table)))
    assert not isinstance(fill, str)
    for name, args in fill.calls:
        assert sim.execute(name, args)["ok"]
    assert [page_text(p) for p in sim.doc["pages"]] == [variant.expected(row) for row in variant.data]
