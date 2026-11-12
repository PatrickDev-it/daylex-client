"""Rows of a table the run edits: no blank row, no row twice, no dated row the user did not ask for, and an event
that now has a date replaces its "da fissare" row instead of sitting next to it.

Risk-based (2026-11-11 audit): no test reached these branches of review_call; a lawyer's deadline table is the
document where a doubled or invented row costs the most.
"""

from __future__ import annotations

from typing import Any

from paperagent_server.checks import Call, review_call

OLD_ROWS = [["12/01/2026", "Deposito del ricorso"], ["Udienza di comparizione", "da fissare"]]
DOCUMENT = {"pages": [{"blocks": [
    {"type": "table", "columns": ["Data", "Attività"], "rows": OLD_ROWS},
    {"type": "paragraph", "text": "Il 20/02/2026 la controparte ha notificato la memoria."}]}]}


def _update(rows: list[list[str]], prompt: str = "Aggiorna la tabella delle scadenze.",
            calls: list[Call] | None = None) -> str | None:
    args = {"page": 1, "block": 1, "content": {"type": "table", "columns": ["Data", "Attività"], "rows": rows}}
    return review_call(prompt, DOCUMENT, calls or [], "update_block", args)


def test_a_blank_row_is_refused_in_a_new_or_edited_table() -> None:
    table: dict[str, Any] = {"page": 1, "columns": ["Data", "Attività"], "rows": [["12/01/2026", "Deposito"], ["", " "]]}
    assert "riga vuota" in (review_call("Crea la tabella.", DOCUMENT, [], "add_table", table) or "")
    assert "riga vuota" in (_update([*OLD_ROWS, ["", ""]]) or "")
    # A new table is not compared with anything else.
    assert review_call("Crea la tabella.", DOCUMENT, [], "add_table", {**table, "rows": OLD_ROWS}) is None


def test_a_row_written_twice_is_refused() -> None:
    refused = _update([OLD_ROWS[0], OLD_ROWS[0], OLD_ROWS[1]])
    assert refused is not None and "due volte" in refused and "Deposito del ricorso" in refused


def test_a_dated_row_the_user_did_not_ask_for_is_refused() -> None:
    # The date is in the document, so it is not invented - but nobody asked for the row.
    refused = _update([*OLD_ROWS, ["20/02/2026", "Notifica della memoria"]])
    assert refused is not None and "20/02/2026" in refused and "non ha chiesto" in refused
    asked = "Aggiungi alla tabella la notifica della memoria del 20/02/2026."
    assert _update([*OLD_ROWS, ["20/02/2026", "Notifica della memoria"]], prompt=asked) is None


def test_an_event_that_now_has_a_date_replaces_its_pending_row() -> None:
    prompt = "Il giudice ha fissato l'udienza di comparizione al 15/04/2026: aggiorna la tabella."
    kept = _update([*OLD_ROWS, ["15/04/2026", "Udienza di comparizione"]], prompt=prompt)
    assert kept is not None and "sostituisci quella riga" in kept
    assert _update([OLD_ROWS[0], ["15/04/2026", "Udienza di comparizione"]], prompt=prompt) is None


def test_after_a_renumbering_call_the_old_table_is_unknown_and_not_compared() -> None:
    shifted = [Call("insert_block", {"page": 1, "position": 1, "block": {"type": "paragraph", "text": "Premessa."}},
                    {"ok": True})]
    assert _update([OLD_ROWS[0], OLD_ROWS[0], OLD_ROWS[1]], calls=shifted) is None
