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

from daylex_server.agent.capability import _CATALOG
from daylex_server.agent.gates import Kind, whole_pages
from daylex_server.agent.runs import RunManager
from daylex_server.agent.scope import IntentGate
from daylex_server.agent.situations import Situation
from daylex_server.casefile.document_review import DocumentReview, ReviewUnavailable
from daylex_server.casefile.fascicolo import Store
from daylex_server.legal.library import Library

FOLLOW_UPS = ["la seconda", "quella più rischiosa", "sì, procedi così", "e per l'altra parte?"]


@pytest.mark.parametrize("capability", ["available", "partial", "unavailable"])
def test_a_request_the_filter_finds_unclear_reaches_the_agent_whatever_it_says_of_the_tools(capability: str) -> None:
    gate = IntentGate(DecisionModel({"purpose": "unclear", "capability": capability}), _CATALOG)
    for prompt in FOLLOW_UPS:
        assert asyncio.run(gate.assess({"prompt": prompt})).say is None, prompt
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
    assert log["tools"] == {"replace_text": 8} and not asked


@pytest.mark.parametrize("count", [14, 30])
def test_a_page_by_page_rewrite_can_finish_after_the_first_step_window(
        tmp_path: Path, count: int) -> None:
    pages = [{"title": f"Pagina {n}", "blocks": [_para(f"Testo della pagina {n} da rendere più formale.")]}
             for n in range(1, count + 1)]
    document = {"metadata": {"title": "Atto lungo"}, "pages": pages}
    rewrites = [("tools", [("update_page", {"page": n, "blocks": [_para(f"Testo formale della pagina {n}.")]})])
                for n in range(1, count + 1)]
    events, log, _ = _run(tmp_path, "Rendi più formale ogni pagina dell'atto.", rewrites, copy.deepcopy(document))
    assert log["outcome"] == "done" and log["steps"] == count + 1 and log["tools"] == {"update_page": count}
    assert events[-1]["type"] == "done"


def test_annotations_preserve_every_surrounding_word_and_target_only_this_editor(tmp_path: Path) -> None:
    from daylex_server.docsim import DocSim
    doc = {"pages": [{"title": "Sintesi", "blocks": [_para("Prima (alfa) dopo (beta).")]}]}
    prompt = "Evidenzia e sottolinea tutti gli appunti tra parentesi."
    events, log, _ = _run(tmp_path, prompt, [], doc, features=("documentStyle", "inlineHighlight"))
    app = DocSim(doc)
    for event in events:
        if event["type"] == "tool_call":
            assert app.execute(event["name"], event["arguments"])["ok"]
    assert log["outcome"] == "done" and log["tools"] == {"replace_text": 2}
    assert app.blocks()[0]["text"] == "Prima ==__(alfa)__== dopo ==__(beta)__==."
    for command, features in [(prompt, ()), (prompt[:-1] + " nel documento secondario.", ("inlineHighlight",))]:
        events, log, _ = _run(tmp_path, command, [], doc, features=features)
        assert log["outcome"] == "stuck" and all(e["type"] != "tool_call" for e in events)


@pytest.mark.parametrize("prompt", [
    "Evidenzia e sottolinea gli appunti nel documento secondario.",
    "Sottolinea ed evidenzia gli appunti tra parentesi.",
    "Puoi evidenziare e sottolineare gli appunti tra parentesi?",
    "Evidenzia e sottolinea tutti gli appunti.",
    "Evidenzia e sottolinea gli appunti, che sono tra parentesi.",
    "Nel documento secondario evidenzia e sottolinea gli appunti, per favore."])
def test_common_wordings_of_the_note_command_mark_every_note_inline(prompt: str) -> None:
    from daylex_server.agent import inline_notes
    doc = {"pages": [{"blocks": [_para("Prima (alfa) dopo (beta).")]}]}
    calls = inline_notes.replacements(prompt, doc, secondary_open=True)
    assert {c["find"]: c["replace"] for c in calls} == {"(alfa)": "==__(alfa)__==", "(beta)": "==__(beta)__=="}


def test_notes_without_parentheses_and_the_whole_text_stay_with_the_agent() -> None:
    from daylex_server.agent import inline_notes
    plain = {"pages": [{"blocks": [_para("Appunto: verificare la data.")]}]}
    assert inline_notes.replacements("Evidenzia gli appunti.", plain) is None
    assert inline_notes.replacements("Evidenzia gli appunti tra parentesi.", plain) == []
    assert inline_notes.replacements("Evidenzia e sottolinea il testo.", plain) is None


def test_a_scoped_note_command_teaches_the_inline_marks_the_app_renders(tmp_path: Path) -> None:
    doc = {"pages": [{"title": "Sintesi", "blocks": [_para("Prima (alfa) dopo (beta).")]}]}
    prompt = "Evidenzia solo il primo appunto tra parentesi."
    _, _, model = _run(tmp_path, prompt, [("tools", [("replace_text", {"find": "(alfa)", "replace": "==(alfa)=="})]),
                                          ("text", "Fatto.")], doc, features=("documentStyle", "inlineHighlight"))
    sent = json.dumps(model.requests[0], ensure_ascii=False)
    assert "==evidenziato==" in sent and "non cambiare lo stile dell'intero blocco" in sent


_SENTENCE = "Il provvedimento nega il permesso."


@pytest.mark.parametrize(("prompt", "replace", "shown"), [
    (f"Dopo la frase «{_SENTENCE}» aggiungi l'appunto «verificare la notifica», tra parentesi come gli altri appunti "
     "del documento.", f"{_SENTENCE} (appunto: verificare la notifica)", False),
    (f"Evidenzia la frase «{_SENTENCE}».", f"=={_SENTENCE}==", True)])
def test_only_a_request_that_marks_text_is_shown_the_marks(tmp_path: Path, prompt: str, replace: str,
                                                           shown: bool) -> None:
    """q8_hard urbanistica-appunto_nuovo (src27): asked to add a note in brackets, with the highlight guide's
    ==__(appunto)__== in its prompt, the 9B wrote the note in those marks, and once more beside them."""
    doc = {"pages": [{"title": "Appunti", "blocks": [_para(f"{_SENTENCE} Riferimento PRATICA-1."),
                                                     _para("Il termine decorre. (appunto: calcolare il termine)")]}]}
    _, _, model = _run(tmp_path, prompt, [("tools", [("replace_text", {"find": _SENTENCE, "replace": replace})]),
                                          ("text", "Fatto.")], doc, features=("documentStyle", "inlineHighlight"))
    sent = json.dumps(model.requests[0], ensure_ascii=False)
    assert ("==__(appunto)__==" in sent) is shown
    assert "solo il documento aperto è modificabile" in sent


def test_parenthetical_references_are_not_automatically_treated_as_notes():
    from daylex_server.agent import inline_notes
    doc = {"pages": [{"blocks": [_para("Consegna (art. 12) entro domani (verificare).")]}]}
    assert inline_notes.replacements("Evidenzia gli appunti tra parentesi", doc) is None
    calls = inline_notes.replacements("Evidenzia il testo tra parentesi", doc)
    assert [c["find"] for c in calls] == ["(art. 12)", "(verificare)"]
    assert inline_notes.scope_problem("Sottolinea il prezzo nel documento secondario.", frozenset())


@pytest.mark.parametrize("prompt", [
    "Nel secondo e nel terzo paragrafo evidenzia e sottolinea gli appunti tra parentesi; i riferimenti tra parentesi a "
    "norme e documenti non sono appunti e restano come sono.",
    "Evidenzia e sottolinea soltanto gli appunti tra parentesi del secondo e del terzo paragrafo. Lascia senza segni i "
    "riferimenti a norme e documenti e il primo paragrafo."])
def test_the_notes_a_request_marks_are_held_at_the_close_in_the_paragraphs_it_names(prompt: str) -> None:
    """q8_hard appunti: the 9B marked the second paragraph's note and closed, the third left as it was, 5 runs in 6."""
    from daylex_server.agent import inline_notes
    first, second, third = "(appunto: chiedere conferma)", "(appunto: verificare la data)", "(appunto: confrontare)"
    texts = [f"Fatto. {first} Riferimento X.", f"Fatto. {second} Vedi (art. 1218 c.c.).",
             f"Memoria (doc. 4) depositata. {third} (di seguito «la Memoria»)", "Prossima udienza (Roma)."]

    def left(*changes: tuple[int, str, str]) -> dict:
        blocks = list(texts)
        for n, old, new in changes:
            blocks[n] = blocks[n].replace(old, new)
        return {"pages": [{"blocks": [_para(text) for text in blocks]}]}

    marked = (1, second, f"==__{second}__=="), (2, third, f"==__{third}__==")
    [undone] = inline_notes.unmarked(prompt, left(marked[0]))
    assert third in undone and "blocco 3" in undone and f"==__{third}__==" in undone
    assert inline_notes.unmarked(prompt, left(*marked)) == []
    inside = (1, second, "(==__appunto: verificare la data__==)"), (2, third, f"__=={third}==__")
    assert inline_notes.unmarked(prompt, left(*inside)) == []
    [reference] = inline_notes.unmarked(prompt, left(*marked, (2, "(doc. 4)", "==(doc. 4)==")))
    assert "(doc. 4)" in reference and "riferimento" in reference
    [outside] = inline_notes.unmarked(prompt, left(*marked, (0, first, f"=={first}==")))
    assert first in outside and "non nomina" in outside
    assert inline_notes.unmarked("Riassumi gli appunti tra parentesi.", left()) == []


def test_late_contract_clause_survives_compaction_and_does_not_trigger_law_search() -> None:
    from daylex_server.agent.context import compact_document
    from daylex_server.legal.router import document_only, legal_intent
    prompt = "Riassumi l’art. 12 del contratto"
    doc = {"pages": [{"title": str(n), "blocks": [_para("Premessa " * 100)]} for n in range(18)]}
    doc["pages"][-1]["blocks"] = [_para("Art. 120 - Altra clausola"), _para("Premessa " * 700 + "\nArt. 12 - Consegna differita")]
    packed = compact_document(doc, 1000, request=prompt, focus_page=1)
    assert packed and len(packed) <= 1000 and '"page":18,"block":2' in packed and "Consegna differita" in packed
    assert document_only(prompt) and not legal_intent(prompt, parere=True)
    assert not document_only(prompt + " e verifica la normativa applicabile")
    assert legal_intent("Evidenzia i rischi di recesso")


def test_the_clause_of_the_open_contract_asked_for_by_its_subject_is_read_not_researched() -> None:
    """long_chat in fix9: «Quale articolo del contratto aperto disciplina la sospensione?» went to the library, and the
    9B read the suspension of the D.Lgs. 66/2010 and of the c.p.c. beside the contract. Which clause of the document
    governs a subject is the document's to say; a question that also asks for the law keeps the search."""
    from daylex_server.legal.router import document_only, legal_intent
    prompt = ("Quale articolo del contratto aperto disciplina la sospensione? Indica il numero dell'articolo e il "
              "termine. Non modificare il documento.")
    assert document_only(prompt) and not legal_intent(prompt)
    assert document_only("In quale clausola dell'accordo è prevista la penale?")
    assert not document_only("Quale articolo del contratto disciplina il recesso, ed è valido per la legge?")
    assert not document_only("Quale articolo del codice civile disciplina la risoluzione?")


def test_a_clause_asked_for_by_its_subject_leads_the_document_whatever_the_chat_before() -> None:
    from daylex_server.agent.context import compact_document
    from evals.long_chat import contract
    doc = contract()
    prompt = ("Quale articolo del contratto aperto disciplina il rinnovo? Indica il numero dell'articolo e il termine. "
              "Non modificare il documento.")
    for budget in (24000, 1500):
        packed = compact_document(doc, budget, request=prompt)
        focus = packed.split("\n", 2)[1]
        assert packed.startswith("PASSI DEL DOCUMENTO APERTO") and len(packed) <= budget
        assert "Art. 13 – Rinnovo" in focus and "46 giorni" in focus
        assert "Cessione del contratto" not in focus and "Modifiche" not in focus
    assert "rinnov" not in compact_document(doc, 24000, request="Riassumi il contratto aperto.")[:40].lower()


def test_confirmed_writes_compact_only_old_accepted_payloads():
    from daylex_server.agent.admission import compact_acknowledged_writes
    payload = json.dumps({"page": 9, "blocks": [_para("bozza " * 200)]})
    messages = []
    for i, (operation, ok) in enumerate([("update_page", True), ("update_page", False),
                                         ("read_document", True), ("update_page", True)]):
        messages.extend([{"role": "assistant", "tool_calls": [{"id": str(i),
                         "function": {"name": operation, "arguments": payload}}]},
                         {"role": "tool", "tool_call_id": str(i), "content": json.dumps({"ok": ok})}])
    compact_acknowledged_writes(messages)
    args = [m["tool_calls"][0]["function"]["arguments"] for m in messages[::2]]
    assert json.loads(args[0])["page"] == 9 and "blocks" not in json.loads(args[0])
    assert args[1:] == [payload] * 3


def test_reading_a_clause_never_requests_a_write_and_a_mixed_edit_stays_writable():
    from daylex_server.agent.workflow import read_only
    assert read_only("Quale giorno di consegna prevede l’art. 12 del contratto? Rispondi in una frase.")
    assert not read_only("Quale giorno prevede il contratto? Sottolinea la data.")
    assert read_only("Ora quale giorno prevede l'art. 12? Scrivi soltanto la data.")
    assert not read_only("Ora quale giorno prevede l'art. 12? Scrivi soltanto la data nel documento.")


def _page(title: str, text: str) -> dict[str, object]:
    return {"title": title, "blocks": [_para(text)]}


PARERE = [_page("Premessa", "Il parere riguarda la caparra versata da Rossi al venditore."),
          _page("Fatto", "Rossi ha versato la somma a titolo di caparra confirmatoria."),
          _page("Diritto", "La caparra confirmatoria resta acquisita alla parte non inadempiente.")]


def test_an_atto_cut_at_the_output_limit_keeps_the_pages_written_whole_and_goes_on_from_the_next(
        tmp_path: Path) -> None:
    whole = json.dumps({"title": "Parere sulla caparra", "pages": PARERE}, ensure_ascii=False)
    cut_at = whole.index("La caparra confirmatoria resta")
    add = ("tools", [("add_page", {"page": {"title": "Diritto", "blocks": [_para(
        "La caparra confirmatoria resta acquisita alla parte non inadempiente.")]}})])
    events, log, model = _run(tmp_path, "Scrivi un parere sulla caparra confirmatoria.",
                              [("cut", "create_document", whole[:cut_at]), add, ("text", "Ho scritto il parere.")])
    created = next(e for e in events if e["type"] == "tool_call" and e["name"] == "create_document")
    assert [p["title"] for p in created["arguments"]["pages"]] == ["Premessa", "Fatto"]
    assert log["split"] is True and log["salvaged"] == 2 and log["outcome"] == "done"
    assert log["tools"] == {"create_document": 1, "add_page": 1} and Kind.ARGUMENTS not in log.get("refused", {})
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


NOTA = {"title": "Nota", "blocks": [_para("Primo punto da verificare."), _para("Secondo punto da verificare."),
                                    _para("Terzo punto da verificare.")]}


def test_a_document_cut_inside_its_only_page_keeps_the_blocks_written_whole() -> None:
    whole = json.dumps({"title": "Nota", "pages": [NOTA]}, ensure_ascii=False)
    kept = whole_pages("create_document", whole[:whole.index("Terzo")])
    assert kept == ({"title": "Nota", "pages": [{"title": "Nota", "blocks": NOTA["blocks"][:2]}]}, 0)


def test_a_constrained_delivery_cut_at_the_output_limit_keeps_what_it_wrote_whole_and_goes_on(tmp_path: Path) -> None:
    # The 9B, bancario-temporal_gap 27-11: the delivery repair wrote one long page, schema-constrained, to the
    # 4096-token cap; the cut JSON was no call at all and the run ended stuck with the note written and lost.
    whole = json.dumps({"title": "Nota", "pages": [NOTA]}, ensure_ascii=False)
    rest = ("tools", [("add_page", {"page": {"title": "Nota (segue)", "blocks": NOTA["blocks"][2:]}})])
    events, log, model = _run(tmp_path, "Scrivi nel documento una nota operativa sui punti da verificare.",
                              [("text", "Ecco la nota con i punti da verificare."),
                               ("text", whole[:whole.index("Terzo")], "length"), rest, ("text", "Ho scritto la nota.")])
    assert model.schemas[1] is not None
    created = next(e for e in events if e["type"] == "tool_call" and e["name"] == "create_document")
    assert created["arguments"]["pages"][0]["blocks"] == NOTA["blocks"][:2]
    assert log["outcome"] == "done" and log["tools"] == {"create_document": 1, "add_page": 1}
    answer = json.loads(next(m for m in model.requests[2] if m["role"] == "tool")["content"])
    assert answer["ok"] and "add_page" in answer["summary"]


def test_a_constrained_delivery_after_a_refusal_is_told_what_to_fix(tmp_path: Path) -> None:
    # The 9B, finanziario-temporal_gap 27-11: provenance refused the note, and each constrained retry, told only to
    # complete the document, wrote the same JSON again until the run ended stuck.
    served = {"title": "Nota", "pages": [{"title": "Nota", "blocks": [
        _para("I dati che mancano sono la data e il numero di ruolo.")]}]}
    fixed = {"title": "Nota", "pages": [{"title": "Nota", "blocks": [_para("Data: [data]. Ruolo: [numero di ruolo].")]}]}
    _, log, model = _run(tmp_path, "Scrivi nel documento una nota operativa sui punti da verificare.",
                         [("tools", [("create_document", served)]), ("text", "Ho scritto la nota."),
                          ("text", json.dumps(fixed, ensure_ascii=False)), ("text", "Ho scritto la nota.")])
    repair = next(i for i, schema in enumerate(model.schemas) if schema)
    assert "«I dati che mancano sono» è linguaggio di servizio" in model.requests[repair][-1]["content"]
    assert log["outcome"] == "done" and log["refused"] == {Kind.SERVICE_LANGUAGE: 1}


def test_only_the_pages_of_a_create_document_are_kept() -> None:
    whole = json.dumps({"title": "Parere", "pages": PARERE[:2]}, ensure_ascii=False)
    assert whole_pages("create_document", whole[:-1])[1] == 2  # type: ignore[index]
    assert whole_pages("create_document", whole[:-2]) is not None
    assert whole_pages("add_page", json.dumps({"page": PARERE[0]})[:-3]) is None
    tail = json.dumps({"pages": PARERE[:1], "title": "Parere"}, ensure_ascii=False)
    assert whole_pages("create_document", tail[:-4]) is None
    tricky = json.dumps({"title": "Parere \"pages\": [", "pages": [_page("A } ] \\ \"", "x"), _page("B", "y")]},
                        ensure_ascii=False)
    kept = whole_pages("create_document", tricky[:tricky.index('"B"')])
    assert kept is not None and kept[1] == 1 and kept[0]["pages"][0]["title"] == "A } ] \\ \""


def test_an_export_the_model_cannot_clear_of_a_language_issue_ends_exported_with_the_issue_said(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from daylex_server.casefile.document_review import DocumentReview
    from daylex_server.protocol import Step

    async def stubborn(self: DocumentReview, text: str) -> list:  # type: ignore[type-arg]
        at = text.find("rilettuto")
        return [{"offset": at, "length": 9, "message": "Possibile errore di battitura.",
                 "rule": {"id": "MORFOLOGIK_RULE_IT_IT", "issueType": "misspelling"},
                 "replacements": [{"value": "riflettuto"}]}] if at >= 0 else []

    monkeypatch.setattr(DocumentReview, "_matches", stubborn)
    doc = {"metadata": {"title": "Diffida"}, "pages": [{"title": "Diffida", "blocks": [_para(
        "Abbiamo rilettuto il contratto e vi diffidiamo al pagamento.")]}]}
    export = ("tools", [("export_pdf", {})])
    # The server's own export of an order only to export is the first one the language check refuses.
    events, log, _ = _run(tmp_path, "Esporta la diffida in PDF.", [export, export, ("text", "Ecco il PDF.")],
                          doc, grammar_url="http://unused")
    assert log["refused"] == {Kind.GRAMMAR: 2} and log["outcome"] == "done"
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["export_pdf"]
    shown = [e["detail"] for e in events if e["type"] == "status" and e["kind"] == Step.DEGRADED]
    assert shown and "rilettuto" in shown[0]
