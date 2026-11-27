"""rfc/043: a short request in the middle of a chat ("mi scrivi il pdf") reaches the agent with the lawyer's earlier
turns it leans on, quoted in their own words next to the request and never in its place."""

import asyncio
import dataclasses
import json

from test_intent_web import DecisionModel
from test_runs import ScriptedModel, _settings

from daylex_server.agent.capability import _CATALOG
from daylex_server.agent.context import RECALLED_MARKER, REQUEST_MARKER, resolved_request, user_message
from daylex_server.agent.runs import RunManager
from daylex_server.agent.scope import (
    INTENT_MAX_TOKENS,
    INTENT_SCHEMA,
    TASK_TURNS,
    IntentGate,
    Resolution,
    intent_message,
    resolution_of,
)
from daylex_server.casefile.fascicolo import Store
from daylex_server.legal.library import Library

DIRECTIVE = "e se sostenessimo l'eccezione di inadempimento ex 1460, tono asciutto, massimo tre pagine?"
HISTORY = [{"role": "user", "text": "cosa dice il decreto"}, {"role": "assistant", "text": "Il decreto ingiunge."},
           {"role": "user", "text": DIRECTIVE}, {"role": "assistant", "text": "La linea regge."}]
READING = {"purpose": "legal", "capability": "available", "self_contained": False, "turns": [2]}


def test_the_filter_names_turns_and_never_writes_a_reading() -> None:
    assert set(INTENT_SCHEMA["required"]) == {"purpose", "capability", "self_contained", "turns"}
    assert INTENT_SCHEMA["properties"]["turns"]["maxItems"] == TASK_TURNS and INTENT_MAX_TOKENS <= 100


def test_a_reading_needs_an_implicit_request_and_a_turn_the_lawyer_wrote() -> None:
    request = {"prompt": "mi scrivi il pdf", "history": HISTORY}
    assert resolution_of(READING, request) == Resolution(((2, DIRECTIVE),))
    assert resolution_of({**READING, "self_contained": True}, request) is None
    assert resolution_of({**READING, "turns": []}, request) is None
    assert resolution_of(READING, {"prompt": "mi scrivi il pdf"}) is None
    assert resolution_of({**READING, "turns": [2, 9, 2, "1", 1]}, request).recalled == (
        (1, "cosa dice il decreto"), (2, DIRECTIVE))


def test_the_filter_reads_the_lawyers_turns_numbered() -> None:
    data = json.loads(intent_message({"prompt": "mi scrivi il pdf", "history": HISTORY}))
    assert data["user_turns"] == [{"n": 1, "text": "cosa dice il decreto"}, {"n": 2, "text": DIRECTIVE}]


def test_the_recalled_turns_follow_the_lawyers_words_and_the_editor_is_not_the_case_file() -> None:
    assert resolved_request(()) == ""
    message = user_message("mi scrivi il pdf", None, 0, None, [("decreto.pdf", "application/pdf")],
                           resolved=resolved_request(((2, DIRECTIVE),)))
    assert message.index(REQUEST_MARKER + "mi scrivi il pdf") < message.index(RECALLED_MARKER + "[2] " + DIRECTIVE)
    assert "Nessun documento aperto" not in message and "Nessun atto aperto nell'editor." in message
    assert RECALLED_MARKER not in user_message("cosa dice il decreto", None, 0, None, [])


def test_the_agent_receives_the_turns_and_the_log_only_counts_them(tmp_path) -> None:
    async def run(data):
        settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
        manager = RunManager(settings, ScriptedModel([]), Library(""), Store(str(tmp_path / "files")))
        manager.intent = IntentGate(DecisionModel(data), _CATALOG)
        return await manager.prepare({"sessionId": "s", "prompt": "mi scrivi il pdf", "history": HISTORY})

    plan = asyncio.run(run(READING))
    last = plan.messages[-1]["content"]
    assert REQUEST_MARKER + "mi scrivi il pdf" in last and RECALLED_MARKER + "[2] " + DIRECTIVE in last
    assert (plan.preflight_metrics["resolved"], plan.preflight_metrics["resolvedTurns"]) == (1, 1)
    assert DIRECTIVE not in json.dumps(plan.preflight_metrics)

    plain = asyncio.run(run({**READING, "self_contained": True}))
    assert RECALLED_MARKER not in plain.messages[-1]["content"]
    assert (plain.preflight_metrics["resolved"], plain.preflight_metrics["resolvedTurns"]) == (0, 0)


LONG_CHAT_ASK = ("Quale articolo del contratto aperto disciplina la sospensione? Indica il numero dell'articolo e il "
                 "termine. Non modificare il documento.")


def test_a_question_about_its_own_clause_does_not_lean_on_a_question_about_another() -> None:
    """long_chat in fix9, both runs: after eight turns about arts. 1, 8 and 15 the filter read the question about
    the suspension as leaning on «Cosa prevede l'art. 8?», and the 9B answered about the termination (31 days),
    once even saying the contract had no article on suspension. Two questions about two clauses are two questions;
    a question still leans on a turn about its own clause, and on an instruction given for another."""
    from evals.long_chat import contract, history
    doc = contract()
    request = {"prompt": LONG_CHAT_ASK, "history": history(8, 22), "document": doc}
    assert [h for h in request["history"] if h["role"] == "user"][7]["text"] == "Cosa prevede l'art. 8?"
    assert resolution_of({**READING, "turns": [8]}, request) is None
    same = {**request, "history": [{"role": "user", "text": "Cosa prevede l'art. 22?"},
                                   {"role": "assistant", "text": "Riguarda la sospensione."}]}
    assert resolution_of({**READING, "turns": [1]}, same) == Resolution(((1, "Cosa prevede l'art. 22?"),))
    rule = "nell'art. 3 sostituisci «giorni» con «giorni lavorativi»"
    told = {"prompt": "puoi fare lo stesso nell'art. 5?", "document": doc,
            "history": [{"role": "user", "text": rule}, {"role": "assistant", "text": "Fatto."}]}
    assert resolution_of({**READING, "turns": [1]}, told) == Resolution(((1, rule),))


def test_the_clause_the_request_names_by_its_subject_leads_the_document_shown(tmp_path) -> None:
    """The document's passages put first are the request's own clause, not a recalled turn's, also when the request
    names the clause by its subject: «Art. 8 – Risoluzione» led the document the 9B read about the suspension."""
    from daylex_server.agent.context import compact_document
    from evals.long_chat import contract
    doc = contract()
    shown = compact_document(doc, 20000, request=LONG_CHAT_ASK)
    assert shown.index("Art. 22 – Sospensione") < shown.index("Art. 8 – Risoluzione")

    async def run():
        settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
        manager = RunManager(settings, ScriptedModel([]), Library(""), Store(str(tmp_path / "files")))
        manager.intent = IntentGate(DecisionModel({**READING, "turns": [1]}), _CATALOG)
        return await manager.prepare({"sessionId": "s", "prompt": "e l'altra clausola, quella sulla sospensione?",
                                      "document": doc, "history": [
                                          {"role": "user", "text": "nell'art. 8 togli il termine"},
                                          {"role": "assistant", "text": "Fatto."}]})

    last = asyncio.run(run()).messages[-1]["content"]
    assert RECALLED_MARKER + "[1] nell'art. 8 togli il termine" in last
    passages = last[last.index("PASSI DEL DOCUMENTO APERTO"):]
    assert passages.index("Art. 22 – Sospensione") < passages.index("Art. 8 – Risoluzione")
