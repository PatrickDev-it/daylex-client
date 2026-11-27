"""rfc/046 C3: a reply sent back for its sources is repaired in the contested sentences only (TARGETED_REPAIR).

Measured 2026-11-12: the provenance repair wrote the whole reply again, +56 s on a run. With the switch on the
model writes again only the sentences that fail the same check on their own; the reply so amended passes every
check again, else the whole reply is written again as before, within the same budget of repairs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_runs import DOC, _run

from daylex_server.agent.repair import _MARKER, contested_spans, reply_sentences, splice
from daylex_server.agent.runstate import Phase

BAD = "Il documento chiede una discussione [inesistente.pdf, p. 1]."
GOOD = [f"Questo è il punto {n} della spiegazione dell'istanza, in termini generali." for n in range(19)]
REPLY = " ".join([*GOOD[:10], BAD, *GOOD[10:]])


@pytest.mark.parametrize("streamed", [False, True])
def test_one_contested_sentence_of_twenty_is_the_only_one_written_again(tmp_path: Path, streamed: bool) -> None:
    events, log, model = _run(tmp_path, "Spiegami l'istanza", [("text", REPLY), ("text", json.dumps({"frasi": [""]}))],
                              DOC, targeted_repair=True, stream_reply=streamed)
    request = json.dumps(model.requests[1], ensure_ascii=False)
    assert "inesistente.pdf" in model.requests[1][-1]["content"]
    assert not any(sentence in request for sentence in GOOD)
    assert len(model.requests) == 2 and log["outcome"] == "done"
    assert log["targetedRepair"] == {"tried": 1, "passed": 1, "sentences": 1}
    assert log["repairAttempts"] == {"reply_provenance": 1}
    assert [c["phase"] for c in log["calls"]][:2] == [Phase.REPLY, Phase.TARGETED_REPAIR]
    visible = "".join(e["text"] for e in events if e["type"] == "text")
    assert "inesistente" not in visible and all(visible.count(sentence) == 1 for sentence in GOOD)


def test_a_targeted_repair_that_does_not_pass_falls_back_to_the_whole_reply(tmp_path: Path) -> None:
    script = [("text", REPLY), ("text", json.dumps({"frasi": [BAD]})), ("text", " ".join(GOOD))]
    events, log, model = _run(tmp_path, "Spiegami l'istanza", script, DOC, targeted_repair=True)
    assert log["targetedRepair"] == {"tried": 1, "passed": 0, "sentences": 1}
    assert _MARKER in model.requests[2][-1]["content"] and log["outcome"] == "done"
    assert log["repairAttempts"] == {"reply_provenance": 1}
    assert "inesistente" not in "".join(e["text"] for e in events if e["type"] == "text")


def test_without_the_switch_the_whole_reply_is_written_again(tmp_path: Path) -> None:
    _, log, model = _run(tmp_path, "Spiegami l'istanza", [("text", REPLY), ("text", " ".join(GOOD))], DOC)
    assert _MARKER in model.requests[1][-1]["content"] and "targetedRepair" not in log
    assert [c["phase"] for c in log["calls"]][:2] == [Phase.REPLY, Phase.PROVENANCE_REPAIR]


def test_a_targeted_repair_touches_at_most_half_the_reply_and_leaves_no_double_space() -> None:
    text = "Prima frase. Seconda frase. Terza frase."
    assert contested_spans(text, [False, True, False]) == [reply_sentences(text)[1]]
    assert contested_spans(text, [True, True, False]) is None
    assert contested_spans(text, [False, False, False]) is None
    spans = contested_spans(text, [False, True, False])
    assert splice(text, spans, [""]) == "Prima frase. Terza frase."  # type: ignore[arg-type]
    assert splice(text, spans, ["Seconda, corretta."]) == "Prima frase. Seconda, corretta. Terza frase."  # type: ignore[arg-type]
    cited = "Lo chiede l'atto [atto.pdf, p. 2]. Fine."
    assert [cited[s:e] for s, e in reply_sentences(cited)] == ["Lo chiede l'atto [atto.pdf, p. 2].", "Fine."]


def test_a_repair_with_no_document_to_cite_never_asks_for_a_source_key() -> None:
    from daylex_server.agent.repair import amend_message, repair_message
    from daylex_server.agent.runstate import Plan
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], request="Scrivi la scheda")
    for message in (amend_message(plan, [("L'art. 641 c.p.c. [S1, p. 1] fissa trenta giorni.", "problema")]),
                    repair_message(plan, "problema")):
        assert "ripeti [S1, p. N]" not in message and "articolo" in message
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], doc_names={1: "verbale.docx"})
    assert '"S1": "verbale.docx"' in amend_message(plan, [("Frase [S2, p. 1].", "problema")])


def test_a_repair_of_the_document_is_asked_with_the_tools() -> None:
    """q8 fix12 internazionale-create: the closing check asked to correct the note "con gli strumenti", the frame
    around it said a correction needs no change to the atto, and the 9B replied "Ho corretto la nota" with no call."""
    from daylex_server.agent.repair import repair_message
    from daylex_server.agent.runstate import Plan
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], request="Scrivi la scheda")
    message = repair_message(plan, "CONTROLLO PRIMA DI CHIUDERE - manca un dato. Correggi ora con gli strumenti.")
    assert "Una correzione della chat non richiede modifiche all'atto." not in message
    assert "un problema del documento si corregge con gli strumenti" in message
