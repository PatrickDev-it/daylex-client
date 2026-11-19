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
import json
from pathlib import Path

import pytest
from test_intent_web import DecisionModel
from test_runs import DOC, ScriptedModel, _para, _run, _settings

from paperagent_server.agent.capability import _CATALOG
from paperagent_server.agent.gates import Kind, whole_pages
from paperagent_server.agent.runs import RunManager
from paperagent_server.agent.scope import IntentGate
from paperagent_server.agent.situations import Situation
from paperagent_server.casefile.document_review import DocumentReview, ReviewUnavailable
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.legal.library import Library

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

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):  # type: ignore[no-untyped-def]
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


def _page(title: str, text: str) -> dict[str, object]:
    return {"title": title, "blocks": [_para(text)]}


PARERE = [_page("Premessa", "Il parere riguarda la caparra versata da Rossi al venditore."),
          _page("Fatto", "Rossi ha versato la somma a titolo di caparra confirmatoria."),
          _page("Diritto", "La caparra confirmatoria resta acquisita alla parte non inadempiente.")]


def test_an_atto_cut_at_the_output_limit_keeps_the_pages_written_whole_and_goes_on_from_the_next(
        tmp_path: Path) -> None:
    # 1 run done_idle (2026-11-13): a create_document cut at 4096 tokens was refused whole, then rewritten as its
    # first page only, and the run ended idle on edits with the document cut to page 1.
    whole = json.dumps({"title": "Parere sulla caparra", "pages": PARERE}, ensure_ascii=False)
    cut_at = whole.index("La caparra confirmatoria resta")  # in the middle of page 3
    add = ("tools", [("add_page", {"page": {"title": "Diritto", "blocks": [_para(
        "La caparra confirmatoria resta acquisita alla parte non inadempiente.")]}})])
    events, log, model = _run(tmp_path, "Scrivi un parere sulla caparra confirmatoria.",
                              [("cut", "create_document", whole[:cut_at]), add, ("text", "Ho scritto il parere.")])
    created = next(e for e in events if e["type"] == "tool_call" and e["name"] == "create_document")
    assert [p["title"] for p in created["arguments"]["pages"]] == ["Premessa", "Fatto"]
    assert log["split"] is True and log["salvaged"] == 2 and log["outcome"] == "done"
    assert log["tools"] == {"create_document": 1, "add_page": 1} and Kind.ARGUMENTS not in log.get("refused", {})
    # The history holds the call as it was applied, valid JSON, and the model is told where to go on from.
    sent = next(m for m in model.requests[1] if m["role"] == "assistant")["tool_calls"][0]["function"]["arguments"]
    assert len(json.loads(sent)["pages"]) == 2
    answer = json.loads(next(m for m in model.requests[1] if m["role"] == "tool")["content"])
    assert answer["ok"] and "dalla pagina 3" in answer["summary"] and "add_page" in answer["summary"]


@pytest.mark.parametrize("cut_in", ["Premessa", "Il parere riguarda"])
def test_an_atto_cut_before_its_first_page_is_whole_is_still_redone_page_by_page(tmp_path: Path,
                                                                                 cut_in: str) -> None:
    whole = json.dumps({"title": "Parere sulla caparra", "pages": PARERE}, ensure_ascii=False)
    _, log, _ = _run(tmp_path, "Scrivi un parere sulla caparra confirmatoria.",
                     [("cut", "create_document", whole[:whole.index(cut_in)]), ("text", "Riprovo.")])
    assert log["refused"] == {Kind.ARGUMENTS: 1} and log["salvaged"] == 0 and log["split"] is True


def test_only_the_pages_of_a_create_document_are_kept() -> None:
    whole = json.dumps({"title": "Parere", "pages": PARERE[:2]}, ensure_ascii=False)
    assert whole_pages("create_document", whole[:-1])[1] == 2  # cut after its pages: no page lost  # type: ignore[index]
    assert whole_pages("create_document", whole[:-2]) is not None
    assert whole_pages("add_page", json.dumps({"page": PARERE[0]})[:-3]) is None
    tail = json.dumps({"pages": PARERE[:1], "title": "Parere"}, ensure_ascii=False)
    assert whole_pages("create_document", tail[:-4]) is None  # the title comes after the pages: nothing to keep
    tricky = json.dumps({"title": "Parere \"pages\": [", "pages": [_page("A } ] \\ \"", "x"), _page("B", "y")]},
                        ensure_ascii=False)
    kept = whole_pages("create_document", tricky[:tricky.index('"B"')])
    assert kept is not None and kept[1] == 1 and kept[0]["pages"][0]["title"] == "A } ] \\ \""
