"""rfc/043: a short request in the middle of a chat ("mi scrivi il pdf") reaches the agent with the lawyer's earlier
turns it leans on, quoted in their own words next to the request and never in its place."""

import asyncio
import dataclasses
import json

from test_intent_web import DecisionModel
from test_runs import ScriptedModel, _settings

from paperagent_server.agent.capability import _CATALOG
from paperagent_server.agent.context import RECALLED_MARKER, REQUEST_MARKER, resolved_request, user_message
from paperagent_server.agent.runs import RunManager
from paperagent_server.agent.scope import (
    INTENT_MAX_TOKENS,
    INTENT_SCHEMA,
    TASK_TURNS,
    IntentGate,
    Resolution,
    intent_message,
    resolution_of,
)
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.legal.library import Library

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
    assert resolution_of(READING, {"prompt": "mi scrivi il pdf"}) is None  # nothing earlier to lean on
    # Turn numbers the lawyer never wrote, and repeats, are dropped; the rest come back in order.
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
