"""rfc/043: a short request in the middle of a chat ("mi scrivi il pdf") reaches the agent with how the chat makes it
read, next to the lawyer's own words and never in their place."""

import asyncio
import dataclasses
import json

from test_intent_web import DecisionModel
from test_runs import ScriptedModel, _settings

from paperagent_server.capability import _CATALOG
from paperagent_server.context import RECALLED_MARKER, REQUEST_MARKER, RESOLVED_MARKER, resolved_request, user_message
from paperagent_server.fascicolo import Store
from paperagent_server.legal.library import Library
from paperagent_server.runs import RunManager
from paperagent_server.scope import INTENT_SCHEMA, TASK_TURNS, IntentGate, Resolution, intent_message, resolution_of

DIRECTIVE = "la linea è questa: eccezione di inadempimento ex 1460, tono asciutto, massimo tre pagine"
HISTORY = [{"role": "user", "text": "cosa dice il decreto"}, {"role": "assistant", "text": "Il decreto ingiunge."},
           {"role": "user", "text": DIRECTIVE}, {"role": "assistant", "text": "La linea regge."}]
READING = {"purpose": "legal", "capability": "available", "self_contained": False,
           "task": "Redigi l'opposizione con la linea indicata al turno 2", "turns": [2]}


def test_the_filter_must_say_whether_the_request_reads_on_its_own() -> None:
    assert {"self_contained", "task", "turns"} <= set(INTENT_SCHEMA["required"])
    assert INTENT_SCHEMA["properties"]["turns"]["maxItems"] == TASK_TURNS


def test_a_reading_needs_an_implicit_request_a_task_and_a_conversation() -> None:
    request = {"prompt": "mi scrivi il pdf", "history": HISTORY}
    assert resolution_of(READING, request) == Resolution("Redigi l'opposizione con la linea indicata al turno 2", (2,))
    assert resolution_of({**READING, "self_contained": True}, request) is None
    assert resolution_of({**READING, "task": "  "}, request) is None
    assert resolution_of(READING, {"prompt": "mi scrivi il pdf"}) is None  # nothing earlier to lean on
    # Turn numbers the lawyer never wrote, and repeats, are dropped; at most TASK_TURNS survive.
    assert resolution_of({**READING, "turns": [2, 9, 2, "1", 1]}, request).turns == (2, 1)


def test_the_filter_reads_the_lawyers_turns_numbered() -> None:
    data = json.loads(intent_message({"prompt": "mi scrivi il pdf", "history": HISTORY}))
    assert data["user_turns"] == [{"n": 1, "text": "cosa dice il decreto"}, {"n": 2, "text": DIRECTIVE}]


def test_an_old_directive_the_history_lost_comes_back_by_number() -> None:
    kept = [{"role": "user", "content": "cosa dice il decreto"}]
    text = resolved_request("Redigi l'opposizione", [(2, DIRECTIVE)], kept)
    assert text.startswith(RESOLVED_MARKER + "Redigi l'opposizione")
    assert RECALLED_MARKER + "[2] " + DIRECTIVE in text
    # Still in the history whole: not repeated.
    assert RECALLED_MARKER not in resolved_request("Redigi", [(2, DIRECTIVE)], [{"role": "user", "content": DIRECTIVE}])


def test_the_reading_follows_the_lawyers_words_and_the_editor_is_not_the_case_file() -> None:
    message = user_message("mi scrivi il pdf", None, 0, None, [("decreto.pdf", "application/pdf")],
                           resolved=RESOLVED_MARKER + "Redigi")
    assert message.index(REQUEST_MARKER + "mi scrivi il pdf") < message.index(RESOLVED_MARKER)
    assert "Nessun documento aperto" not in message and "Nessun atto aperto nell'editor." in message
    assert RESOLVED_MARKER not in user_message("cosa dice il decreto", None, 0, None, [])


def test_the_agent_receives_the_reading_and_the_log_only_counts_it(tmp_path) -> None:
    async def run(data, history):
        settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
        manager = RunManager(settings, ScriptedModel([]), Library(""), Store(str(tmp_path / "files")))
        manager.intent = IntentGate(DecisionModel(data), _CATALOG)
        return await manager.prepare({"sessionId": "s", "prompt": "mi scrivi il pdf", "history": history})

    plan = asyncio.run(run(READING, HISTORY))
    last = plan.messages[-1]["content"]
    assert REQUEST_MARKER + "mi scrivi il pdf" in last and RESOLVED_MARKER + READING["task"] in last
    assert (plan.preflight_metrics["resolved"], plan.preflight_metrics["resolvedTurns"]) == (1, 1)
    assert READING["task"] not in json.dumps(plan.preflight_metrics)

    plain = asyncio.run(run({**READING, "self_contained": True}, HISTORY))
    assert RESOLVED_MARKER not in plain.messages[-1]["content"]
    assert (plain.preflight_metrics["resolved"], plain.preflight_metrics["resolvedTurns"]) == (0, 0)
