"""The two checks that keep a lawyer's figures consistent: a table's stated total is the sum of its amounts, and a
figure changed in one block is not still demanded, at its old value, in another.

Risk-based (2026-11-11 audit): these branches decide which amount a diffida asks for, and before this file the
tests reached 1 of the 10 branches of the total check and 10 of the 30 of the stale-figure check.
"""

from __future__ import annotations

from typing import Any

import pytest

from paperagent_server.checks import Call, _stale_figures, review_call

# Every amount below is in the request, so the invented-figure check (which runs after the total) stays silent.
PROMPT = ("Prepara la tabella: onorario 1.000,00 €, spese 250,00 €, acconto 300,00 €, totale 950,00 €, "
          "anticipazioni 1.250,00 € e 1.500,00 €, 900,00 €, nota di credito 100,00 €, -150,00 €, 2.000,00 €.")


def _table(rows: list[list[str]], caption: str = "") -> dict[str, Any]:
    return {"type": "table", "columns": ["Voce", "Importo"], "rows": rows, "caption": caption}


def _total_refusal(table: dict[str, Any], name: str = "add_table") -> str | None:
    args = {"page": 1, **table} if name == "add_table" else {"page": 1, "block": 1, "content": table}
    return review_call(PROMPT, None, [], name, args)


@pytest.mark.parametrize("rows", [
    [["Onorario", "1.000,00 €"], ["Spese", "250,00 €"], ["Totale", "1.250,00 €"]],
    # A payment on account is taken off; the gross sum is accepted too.
    [["Onorario", "1.000,00 €"], ["Spese", "250,00 €"], ["Acconto ricevuto", "300,00 €"], ["Totale", "950,00 €"]],
    [["Onorario", "1.000,00 €"], ["Spese", "250,00 €"], ["Acconto ricevuto", "300,00 €"], ["Totale", "1.250,00 €"]],
    # A negative figure is a deduction even without a deduction word.
    [["Onorario", "1.000,00 €"], ["Rettifica", "-150,00 €"], ["Totale", "850,00 €"]],
    # One item has no sum to check.
    [["Onorario", "1.000,00 €"], ["Totale", "2.000,00 €"]],
])
def test_a_consistent_or_uncheckable_total_passes(rows: list[list[str]]) -> None:
    assert _total_refusal(_table(rows)) is None


def test_a_total_that_is_not_the_sum_is_refused_with_the_right_figure() -> None:
    refused = _total_refusal(_table([["Onorario", "1.000,00 €"], ["Spese", "250,00 €"], ["Totale", "1.500,00 €"]]))
    assert refused is not None and "1.250,00 €" in refused and "1.500,00 €" in refused


def test_a_credit_note_is_subtracted_before_comparing() -> None:
    refused = _total_refusal(_table([["Onorario", "1.000,00 €"], ["Nota di credito", "100,00 €"],
                                     ["Totale", "1.250,00 €"]]))
    assert refused is not None and "900,00 €" in refused


def test_a_total_stated_only_in_the_caption_is_checked() -> None:
    table = _table([["Onorario", "1.000,00 €"], ["Spese", "250,00 €"]], caption="Totale dovuto 1.500,00 €")
    refused = _total_refusal(table)
    assert refused is not None and "1.250,00 €" in refused


def test_a_table_inside_an_updated_block_is_checked() -> None:
    table = _table([["Onorario", "1.000,00 €"], ["Spese", "250,00 €"], ["Totale", "1.500,00 €"]])
    assert "1.250,00 €" in (_total_refusal(table, name="update_block") or "")


def test_a_column_without_one_amount_per_row_is_not_summed() -> None:
    # The description column holds no amount: the amounts column is the one summed.
    rows = [["Onorario 1.000,00 € + spese", "1.000,00 €"], ["Spese", "250,00 €"], ["Totale", "1.250,00 €"]]
    assert _total_refusal(_table(rows)) is None


# -- stale figures ----------------------------------------------------------------------------------------------

def _document(*blocks: str, page_two: tuple[str, ...] = ()) -> dict[str, Any]:
    pages = [{"blocks": [{"type": "paragraph", "text": t} for t in blocks]}]
    if page_two:
        pages.append({"blocks": [{"type": "paragraph", "text": t} for t in page_two]})
    return {"pages": pages}


def _update(page: int, block: int, text: str, ok: bool = True) -> Call:
    return Call("update_block", {"page": page, "block": block, "content": {"type": "paragraph", "text": text}},
                {"ok": ok})


DOCUMENT = _document("Il credito ammonta a 18.450,00 €.", "Si chiede il pagamento del totale di 18.450,00 € entro 15 giorni.")


def test_a_figure_changed_in_one_block_and_still_demanded_in_another_is_reported() -> None:
    stale = _stale_figures(DOCUMENT, [_update(1, 1, "Il credito ammonta a 21.550,00 €.")])
    assert stale == ["18.450,00 € (cambiato a pagina 1 blocco 1) è ancora scritto a pagina 1 blocco 2"]


@pytest.mark.parametrize("also", [
    _update(1, 2, "Si chiede il pagamento del totale di 21.550,00 € entro 15 giorni."),
    Call("replace_text", {"find": "18.450,00 €", "replace": "21.550,00 €"}, {"ok": True}),
    Call("update_page", {"page": 1, "blocks": []}, {"ok": True}),
])
def test_a_block_the_run_also_rewrote_is_not_stale(also: Call) -> None:
    assert _stale_figures(DOCUMENT, [_update(1, 1, "Il credito ammonta a 21.550,00 €."), also]) == []


def test_a_call_the_app_refused_changes_nothing() -> None:
    assert _stale_figures(DOCUMENT, [_update(1, 1, "Il credito ammonta a 21.550,00 €.", ok=False)]) == []


def test_an_old_figure_that_became_an_operand_is_stale_only_where_it_is_the_total() -> None:
    document = _document("Il credito ammonta a 18.450,00 €.",
                         page_two=("Si chiede il pagamento del totale di 18.450,00 €.",
                                   "Fattura n. 12: 18.450,00 € per la fornitura."))
    stale = _stale_figures(document, [_update(1, 1, "Il credito è 18.450,00 € + 3.100,00 € = 21.550,00 €.")])
    assert stale == ["18.450,00 € (cambiato a pagina 1 blocco 1) è ancora scritto a pagina 2 blocco 1"]


def test_a_new_block_that_settles_the_balance_supersedes_the_old_total_in_prose() -> None:
    document = _document("Si chiede il pagamento del totale di 18.450,00 €.")
    insert = Call("insert_block", {"page": 1, "position": 2, "block": {
        "type": "paragraph", "text": "Ricevuto un acconto di 5.000,00 €, residuano 13.450,00 €."}}, {"ok": True})
    stale = _stale_figures(document, [insert], given="acconto di 5.000,00 €")
    assert stale == ["18.450,00 € (ora 13.450,00 €) è ancora chiesto a pagina 1 blocco 1"]
    # The acconto the user gave is an operand, never the new figure; without the residuo nothing is superseded.
    only_payment = Call("insert_block", {"page": 1, "position": 2, "block": {
        "type": "paragraph", "text": "Ricevuto un acconto di 5.000,00 €."}}, {"ok": True})
    assert _stale_figures(document, [only_payment], given="acconto di 5.000,00 €") == []
