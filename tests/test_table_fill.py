"""rfc/047: a page of the document repeated for each row of a case-file table, the cells copied by the server.
Every name, code and date below is made up."""
import io
import json
import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest
from test_runs import _para, _run

from paperagent_server.docsim import DocSim
from paperagent_server.fascicolo import Store
from paperagent_server.gates import Kind
from paperagent_server.ooxml import read, tables
from paperagent_server.series import expand

NAMES = [f"{first} {last}" for last in ("Bianchi", "Ferraro", "Galli", "Marino", "Rinaldi", "Testa", "Villa")
         for first in ("Anna", "Bruno", "Carla", "Dario", "Elena", "Fabio")][:37]
ROWS = [[name, f"{name.split()[1][:3].upper()}{name[:3].upper()}{60 + i % 30}A{i % 28 + 1:02d}Z{100 + i}X",
         f"{i % 28 + 1:02d}/{i % 12 + 1:02d}/{1960 + i % 30}"] for i, name in enumerate(NAMES)]
HEADER = ["Nome e cognome", "Codice fiscale", "Data di nascita"]
TEMPLATE = {"metadata": {"title": "Diffide"}, "pages": [{"title": "Diffida a NOME", "blocks": [
    _para("Spett.le NOME, codice fiscale CODICE, nato il DATA."),
    _para("Con la presente vi diffidiamo dal proseguire nella condotta contestata.")]}]}
FIELDS = [{"testo": "NOME", "colonna": "Nome e cognome"}, {"testo": "CODICE", "colonna": "2"},
          {"testo": "DATA", "colonna": "data di nascita"}]
FILL = {"allegato": "elenco.docx", "pagina": 1, "campi": FIELDS}
PROMPT = "Ripeti la pagina 1 per ogni persona della tabella in elenco.docx."


def _docx(rows: list[list[str]]) -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def cell(text: str) -> str:
        return f'<w:tc><w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p></w:tc>' if text \
            else "<w:tc><w:p/></w:tc>"
    body = "".join("<w:tr>" + "".join(map(cell, row)) + "</w:tr>" for row in rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body><w:p><w:r><w:t>Elenco dei ricorrenti</w:t></w:r>"
                                        f"</w:p><w:tbl>{body}</w:tbl></w:body></w:document>")
    return out.getvalue()


def _fill(tmp_path: Path, script: list[tuple[Any, ...]], rows: list[list[str]], **settings: Any
          ) -> tuple[list[dict[str, Any]], dict[str, Any], Any, dict[str, Any]]:
    """A run with elenco.docx in the case file; the document the app ends with, replayed from the calls it ran."""
    Store(str(tmp_path / "f")).add("s1", "elenco.docx",
                                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _docx(rows))
    events, log, model = _run(tmp_path, PROMPT, script, json.loads(json.dumps(TEMPLATE)), **settings)
    app = DocSim(json.loads(json.dumps(TEMPLATE)))
    for event in events:
        if event["type"] == "tool_call":
            assert app.execute(event["name"], event["arguments"])["ok"]
    return events, log, model, app.doc


def _page_text(page: dict[str, Any]) -> str:
    return "\n".join([page["title"], *(b["text"] for b in page["blocks"])])


@pytest.mark.parametrize("edit_scope", [False, True])  # the series under the morning's switches too (rfc/046 D2)
def test_37_rows_become_37_pages_with_every_cell_copied_exactly(tmp_path: Path, edit_scope: bool) -> None:
    script = [("tools", [("compila_da_tabella", FILL)]), ("text", "Ho preparato una diffida per ogni persona.")]
    events, log, model, doc = _fill(tmp_path, script, [HEADER, *ROWS], table_fill=True, edit_scope=edit_scope)
    assert "compila_da_tabella" in model.tools[0]
    assert "refused" not in log and log["tableFill"] == {"rows": 37, "pages": 37, "skipped": 0, "empty": 0}
    assert len(doc["pages"]) == 37
    for page, (name, code, born) in zip(doc["pages"], ROWS, strict=True):
        assert _page_text(page) == (f"Diffida a {name}\nSpett.le {name}, codice fiscale {code}, nato il {born}.\n"
                                    "Con la presente vi diffidiamo dal proseguire nella condotta contestata.")
    assert len({p["id"] for p in doc["pages"]}) == 37  # each copy is a page of its own
    told = next(m["content"] for m in model.requests[1] if m["role"] == "tool")
    assert "37 pagine compilate" in told and "pagine 1-37" in told
    assert not any(cell in told for row in ROWS for cell in row)  # numbers only: the cells never reach the model
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_page"] + ["add_page"] * 36


def test_off_the_model_never_reads_the_tool_and_a_call_to_it_is_unknown(tmp_path: Path) -> None:
    script = [("tools", [("compila_da_tabella", FILL)]), ("text", "Non posso.")]
    events, log, model, doc = _fill(tmp_path, script, [HEADER, *ROWS])
    assert "compila_da_tabella" not in model.tools[0]
    assert log["refused"] == {Kind.UNKNOWN_TOOL: 1} and "tableFill" not in log
    assert not [e for e in events if e["type"] == "tool_call"]
    assert [_page_text(p) for p in doc["pages"]] == [_page_text(p) for p in DocSim(TEMPLATE).doc["pages"]]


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


def test_one_pass_a_value_holding_another_field_s_text_stays() -> None:
    doc = {"pages": [{"title": "", "blocks": [_para("A NOME, figlio di PADRE NOME.")]}]}
    fill = expand(doc, {"pagina": 1, "campi": [{"testo": "NOME", "colonna": "1"}, {"testo": "PADRE NOME", "colonna": "2"}]},
                  "elenco.docx", [[["Nome", "Padre"], ["NOME PADRE", "Ugo"]]])
    assert not isinstance(fill, str)
    assert fill.calls[0][1]["blocks"][0]["text"] == "A NOME PADRE, figlio di Ugo."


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
    many = [HEADER] + [ROWS[0]] * 250
    assert "al massimo 200 righe" in expand(doc, FILL, "elenco.docx", [many])


def test_the_tables_are_the_ones_the_case_file_reads() -> None:
    data = _docx([HEADER, *ROWS])
    text, _ = read(data, 10**8)
    assert tables(data, 10**8) == [[HEADER, *ROWS]]
    assert "[Tabella]\n" + "\n".join(" | ".join(r) for r in [HEADER, *ROWS]) in text
