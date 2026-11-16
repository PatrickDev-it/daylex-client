"""rfc/046 D1: the real lawyers' runs of 12-13/11/2026 that did not end `done`, one synthetic case per cause.

Each test has the shape the run log showed (counts, tools, refusals: never what was written). The causes and the
table are in rfc/046; two of them need no new case: a reply whose citations the repairs never verify ends in the
error by design (test_workflow_regressions.py::test_repeated_bad_citation_never_becomes_a_success), and an analysis
request with a case file is answered by the analysis card, not the agent (phases.analyse).
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
from pathlib import Path

import pytest
from test_intent_web import DecisionModel
from test_runs import DOC, ScriptedModel, _para, _run, _settings

from paperagent_server.capability import _CATALOG
from paperagent_server.document_review import DocumentReview, ReviewUnavailable
from paperagent_server.fascicolo import Store
from paperagent_server.gates import Kind
from paperagent_server.legal.library import Library
from paperagent_server.runs import RunManager
from paperagent_server.scope import IntentGate
from paperagent_server.voice import Situation

# A lawyer's short follow-ups: what the filter judged unclear four times in a row in one thread (2026-11-12).
FOLLOW_UPS = ["la seconda", "quella più rischiosa", "sì, procedi così", "e per l'altra parte?"]


@pytest.mark.parametrize("capability", ["available", "partial", "unavailable"])
def test_a_request_the_filter_finds_unclear_reaches_the_agent_whatever_it_says_of_the_tools(capability: str) -> None:
    # 4 runs: the filter answered (unclear, unavailable) and the run ended at admission before the model wrote.
    gate = IntentGate(DecisionModel({"purpose": "unclear", "capability": capability}), _CATALOG)
    for prompt in FOLLOW_UPS:
        assert asyncio.run(gate.assess({"prompt": prompt})).say is None, prompt
    # The control: a concrete operation the app does not have still stops.
    missing = IntentGate(DecisionModel({"purpose": "legal", "capability": "unavailable"}), _CATALOG)
    say = asyncio.run(missing.assess({"prompt": "Invia una PEC al cliente"})).say
    assert say is not None and say.situation == Situation.MISSING_OPERATION


def test_four_unclear_turns_in_one_thread_all_reach_the_agent(tmp_path: Path) -> None:
    settings = dataclasses.replace(_settings(tmp_path), intent_gate_mode="enforce")
    manager = RunManager(settings, ScriptedModel([]), Library(""), Store(str(tmp_path / "files")))  # type: ignore[arg-type]
    manager.intent = IntentGate(DecisionModel({"purpose": "unclear", "capability": "unavailable"}), _CATALOG)
    history: list[dict[str, str]] = [{"role": "user", "text": "Quali strategie ho contro Edilnord?"},
                                     {"role": "assistant", "text": "Vedo tre strade: 1. diffida; 2. decreto; 3. ricorso."}]
    for prompt in FOLLOW_UPS:
        plan = asyncio.run(manager.prepare({"sessionId": "s", "prompt": prompt, "history": history}))
        assert plan.admission is None and plan.messages, prompt
        history = [*history, {"role": "user", "text": prompt}, {"role": "assistant", "text": "Procedo."}]


class NoToolsWhenNone(ScriptedModel):
    """As llama-server does: with tool_choice "none" no call can be parsed, the model writes its text."""

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None):  # type: ignore[no-untyped-def]
        if tool_choice == "none":
            self.script = [step for step in self.script if step[0] == "text"]
        async for event in super().stream(messages, tools, max_tokens, sampling, schema, tool_choice):
            yield event


def test_four_searches_sent_again_word_for_word_end_in_an_answer(tmp_path: Path) -> None:
    # 1 run stuck after 7 steps (before answerNow, 38daed5): four searches a step, the refused ones sent again
    # verbatim until the repeat limit, and no answer.
    first = ("tools", [("cerca_fonti", {"query": q}) for q in ("caparra confirmatoria", "recesso e caparra",
                                                             "art. 1385 c.c.", "ritenzione della caparra")])
    again = ("tools", [("cerca_fonti", {"query": q}) for q in ("caparra e risarcimento", "danno ulteriore",
                                                             "termine essenziale", "inadempimento grave")])
    events, log, model = _run(tmp_path, "Spiegami la caparra confirmatoria.",
                              [first, *[again] * 8, ("text", "La caparra resta a chi l'ha ricevuta.")],
                              model_type=NoToolsWhenNone)
    assert log["outcome"] == "done" and log["answerNow"] is True and log["steps"] <= 8
    assert log["refused"][Kind.SEARCH_LIMIT] >= 4 and model.choices[-1] == "none"
    assert "La caparra resta" in "".join(e["text"] for e in events if e["type"] == "text")


def test_an_italian_review_that_does_not_answer_refuses_no_draft_write(tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    # 1 run at step_limit: four draft writes refused because the review engine did not answer, 4 of its 12 steps.
    asked: list[int] = []

    async def flaky(self: DocumentReview, text: str) -> list:  # type: ignore[type-arg]
        asked.append(1)
        if len(asked) % 2:
            raise ReviewUnavailable("Verifica dell'italiano non disponibile.")
        return []

    monkeypatch.setattr(DocumentReview, "_matches", flaky)
    pairs = [("vi diffidiamo", "vi diffidiamo formalmente"), ("formalmente", "formalmente e definitivamente"),
             ("vie legali", "vie legali senza ulteriore avviso"), ("senza ulteriore", "senza alcun ulteriore"),
             ("In difetto", "In mancanza di pagamento"), ("come da fattura", "come risulta dalla fattura"),
             ("Spett.le", "Spettabile"), ("con la presente", "con la presente lettera")]
    writes = [("tools", [("replace_text", {"find": find, "replace": new})]) for find, new in pairs]
    _, log, _ = _run(tmp_path, "Rendi più formale la diffida.", [*writes, ("text", "Ho reso più formale la diffida.")],
                     copy.deepcopy(DOC), grammar_url="http://unused")
    assert log["outcome"] == "done" and Kind.GRAMMAR not in log.get("refused", {})
    assert log["tools"] == {"replace_text": 8} and not asked  # a draft write is never reviewed


def test_a_page_by_page_rewrite_longer_than_the_step_budget_ends_at_the_limit_with_the_pages_kept(
        tmp_path: Path) -> None:
    # 1 run at step_limit: seven update_page and four readings in 12 steps. The limit works as designed: what is
    # written stays written and the run says so; whether such a run deserves more steps is the lawyer's product call.
    pages = [{"title": f"Pagina {n}", "blocks": [_para(f"Testo della pagina {n} da rendere più formale.")]}
             for n in range(1, 13)]
    document = {"metadata": {"title": "Atto lungo"}, "pages": pages}
    rewrites = [("tools", [("update_page", {"page": n, "blocks": [_para(f"Testo formale della pagina {n}.")]})])
                for n in range(1, 13)]
    events, log, _ = _run(tmp_path, "Rendi più formale ogni pagina dell'atto.", rewrites, copy.deepcopy(document))
    assert log["outcome"] == "step_limit" and log["steps"] == 12 and log["tools"] == {"update_page": 12}
    assert events[-1]["type"] == "done"
