"""rfc/046 D2: an edit that also changes blocks the request does not name is refused once (EDIT_SCOPE).

Read from the conversation suite's E_3 rows already on disk (21 rows, synthetic fixture, 2026-11-16): asked to add a
payment to the table, the model also rewrote the opening paragraph - the block the suite reports lost most often -
and sometimes the expert's or the law paragraph. The rule compares blocks, never phrases: a block is named by a word
or a number of the request no other block holds, and a call that changes a block the request does not name, in a
run that changes one it does, is refused once. Sent again, it goes through and the lawyer is told which blocks.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from test_runs import _para, _run

from paperagent_server.agent.checks import Call
from paperagent_server.agent.critique import beyond_request
from paperagent_server.agent.gates import Kind
from paperagent_server.protocol import Step


def opposition() -> dict[str, Any]:
    """The open draft of the conversation suite's edit cases (evals/conversation.py), synthetic."""
    return {"metadata": {"title": "Atto di citazione in opposizione a decreto ingiuntivo", "client": "Laura Rossani"},
            "pages": [
                {"title": "Fatto", "layout": "standard", "blocks": [
                    {"type": "heading", "text": "TRIBUNALE DI PERUGIA", "level": 1},
                    _para("Atto di citazione in opposizione al decreto ingiuntivo n. 512/2026 (R.G. 2210/2026)."),
                    _para("La sig.ra Laura Rossi, rappresentata e difesa dall'avv. Giulia Marchetti, propone "
                          "opposizione al decreto con cui le è ingiunto il pagamento di euro 38.400,00 a saldo del "
                          "contratto d'appalto del 10 marzo 2025."),
                    {"type": "heading", "text": "Fatto", "level": 2},
                    _para("I lavori sono terminati il 30 giugno 2025, con verbale firmato dal solo direttore tecnico "
                          "dell'impresa; il collaudo previsto dall'art. 5 del contratto non è mai stato eseguito."),
                    _para("La perizia del geom. Bruno Galli del 3 ottobre 2025 ha accertato la posa delle tegole non "
                          "conforme alla pendenza di progetto, la guaina sormontata per 5 cm anziché 10 cm e "
                          "l'assenza di scossaline sul colmo. Il costo di ripristino è stimato in euro 12.400,00."),
                    {"type": "table", "caption": "Pagamenti", "columns": ["Data", "Voce", "Importo"],
                     "rows": [["30 giugno 2025", "Saldo richiesto con il decreto", "38.400,00 €"]]},
                ]},
                {"title": "Diritto e conclusioni", "layout": "standard", "blocks": [
                    {"type": "heading", "text": "Diritto", "level": 2},
                    _para("Ai sensi dell'art. 1460 c.c. la committente può rifiutare il pagamento del saldo finché "
                          "l'appaltatore non elimina i vizi denunciati nei termini dell'art. 1667 c.c."),
                    _para("Sulla provvisoria esecuzione: si chiede la sospensione del decreto ai sensi dell'art. 649 "
                          "c.p.c., ricorrendo gravi motivi."),
                    {"type": "heading", "text": "Conclusioni", "level": 2},
                    _para("Voglia l'Ill.mo Tribunale revocare il decreto ingiuntivo opposto. Con osservanza."),
                ]},
            ]}


E_3 = "aggiungi alla tabella dei pagamenti l'acconto del 60% versato il 15 aprile 2025, 57.600,00 euro"
E_2 = ("correggi tre errori: la cliente è Laura Rossani e non Rossi, il geometra è Bruno Valli e non Galli, e il costo "
       "di ripristino è 14.200 euro e non 12.400")
TABLE = ("update_block", {"page": 1, "block": 7, "content": {
    "type": "table", "caption": "Pagamenti", "columns": ["Data", "Voce", "Importo"],
    "rows": [["15 aprile 2025", "Acconto del 60%", "57.600,00 €"],
             ["30 giugno 2025", "Saldo richiesto con il decreto", "38.400,00 €"]]}})
# The opening paragraph rewritten to call the amount a residue: what the E_3 rows lost most often.
OPENING = ("update_block", {"page": 1, "block": 3, "content": _para(
    "La sig.ra Laura Rossi, rappresentata e difesa dall'avv. Giulia Marchetti, propone opposizione al decreto con cui "
    "le è ingiunto il pagamento di euro 38.400,00 quale residuo del corrispettivo del contratto d'appalto del 10 marzo "
    "2025.")})


def _beyond(request: str, done: list[tuple[str, dict[str, Any]]], call: tuple[str, dict[str, Any]]
            ) -> list[tuple[int, int]]:
    return beyond_request(request, opposition(), [Call(n, a, {"ok": True}) for n, a in done], *call)


def test_the_opening_paragraph_rewritten_beside_the_table_is_beyond_the_request() -> None:
    assert _beyond(E_3, [TABLE], OPENING) == [(1, 3)]
    removed = ("remove_block", {"page": 2, "block": 3})
    assert _beyond(E_3, [TABLE], removed) == [(2, 3)]


@pytest.mark.parametrize(("request_", "done", "call"), [
    (E_3, [], TABLE),  # the table alone
    (E_3, [TABLE], ("insert_block", {"page": 1, "position": 8, "block": _para("L'acconto è stato versato.")})),
    # Nothing the request names changed yet: the rule judges a change only beside one the request asked for.
    (E_3, [], OPENING),
    # Both blocks named, each by a name no other block holds.
    (E_2, [("update_block", {"page": 1, "block": 3, "content": _para("La sig.ra Laura Rossani propone opposizione.")})],
     ("update_block", {"page": 1, "block": 6, "content": _para("La perizia del geom. Bruno Valli stima euro 14.200.")})),
    # "Il paragrafo sui vizi": the word names the law paragraph, the expert's one is rewritten - no block named changed.
    ("riscrivi il paragrafo sui vizi in modo più incisivo, senza togliere nessun fatto", [],
     ("update_block", {"page": 1, "block": 6, "content": _para("La perizia accerta tre vizi gravi del tetto.")})),
    ("togli il paragrafo sulla provvisoria esecuzione", [], ("remove_block", {"page": 2, "block": 3})),
])
def test_a_change_the_request_names_is_never_beyond_it(request_: str, done: list[Any], call: Any) -> None:
    assert _beyond(request_, done, call) == []


def test_refused_once_then_on_insistence_the_lawyer_sees_which_blocks(tmp_path: Path) -> None:
    script = [("tools", [TABLE, OPENING]), ("tools", [OPENING]), ("text", "Ho aggiunto l'acconto alla tabella.")]
    events, log, model = _run(tmp_path, E_3, script, opposition(), edit_scope=True)
    assert log["refused"] == {Kind.BEYOND_REQUEST: 1} and log["budgets"] == {Kind.BEYOND_REQUEST: 1}
    refused = next(m for m in model.requests[1] if m["role"] == "tool" and "pagina 1 blocco 3" in m["content"])
    assert '"ok": false' in refused["content"]
    shown = [e for e in events if e["type"] == "status" and e["kind"] == Step.DEGRADED]
    assert [e["detail"] for e in shown] == ["Cambiati anche blocchi che la richiesta non nomina: pagina 1 blocco 3."]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_block"] * 2
    assert log["beyondRequest"] == 1 and log["outcome"] == "done"


def test_without_the_switch_both_edits_go_through_as_before(tmp_path: Path) -> None:
    script = [("tools", [TABLE, OPENING]), ("text", "Ho aggiunto l'acconto alla tabella.")]
    events, log, _ = _run(tmp_path, E_3, script, opposition())
    assert "refused" not in log and not log["beyondRequest"]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_block"] * 2
