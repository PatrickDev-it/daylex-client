"""rfc/040: a chat reply reaches the lawyer a verified sentence at a time, and a sentence the checks send back never
does - not even after good ones."""

from __future__ import annotations

import re

import pytest
from test_runs import DOC, ScriptedModel, _run

from daylex_server.agent import hooks, progressive
from daylex_server.agent.progressive import NARRATION_CHARS, Draft, settled
from daylex_server.kit.llm import Completion

GOOD = ("Il documento è una diffida rivolta a Edilnord. Chiede il pagamento del credito indicato nella fattura. "
        "In mancanza del pagamento la parte annuncia che procederà per vie legali. "
        "La diffida non indica un termine preciso entro cui pagare. ")
BAD = "Il documento chiede anche una discussione orale [inesistente.pdf, p. 1]. "
MORE = "Conviene quindi chiedere alla controparte un termine scritto per il pagamento del credito."


class Writing(ScriptedModel):
    """Writes each text a few characters at a time, as llama-server streams it."""

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):  # type: ignore[no-untyped-def]
        step = self.script[0] if self.script else None
        if step is None or step[0] != "text":
            async for item in super().stream(messages, tools, max_tokens, sampling, schema):
                yield item
            return
        self.requests.append(messages)
        self.tools.append({t["function"]["name"] for t in tools})
        self.script.pop(0)
        for piece in re.findall(r"\S*\s*", step[1]):
            if piece:
                yield piece
        yield Completion(text=step[1], finish_reason="stop", prompt_tokens=10, completion_tokens=5)


@pytest.fixture(autouse=True)
def _every_sentence(monkeypatch):
    monkeypatch.setattr(progressive, "PROBE_EVERY_S", 0.0)


@pytest.fixture
def judged(monkeypatch):
    """Every text the second passes judge, in order."""
    seen: list[str] = []

    async def spy(phases, run, completion):  # type: ignore[no-untyped-def]
        seen.append(completion.text)
        return
        yield

    monkeypatch.setattr(hooks, "POST_REPLY_HOOKS", [hooks.Hook("spy", spy), *hooks.POST_REPLY_HOOKS])
    return seen


def _streamed(tmp_path, prompt, script, document=DOC, **settings):
    events, log, model = _run(tmp_path, prompt, script, document, model_type=Writing, stream_reply=True, **settings)
    return [e["text"] for e in events if e["type"] == "text"], events, log, model


def test_settled_never_ends_inside_a_citation_or_a_quotation():
    text = "Lo dice la sentenza [materiale.txt, p. 1]. Poi la Corte scrive «la pena è ridotta. Il resto"
    assert text[:settled(text)] == "Lo dice la sentenza [materiale.txt, p. 1]."
    assert settled("Una sola frase ancora aperta") == 0
    assert settled("Prima frase. «Citazione aperta. Ancora") == len("Prima frase.")


@pytest.mark.parametrize("text", [
    "Gli interessi sono disciplinati dal D.Lgs. 231/2002, art. 5, che",
    "Lo ha deciso Cass. civ., sez. III, 12 marzo 2020, n. 7",
    "Vedi Corte cost. Sent. n. 99/2020, che",
    "Il file è diffida.pdf e la posta avv.rossi@pec.it oppure www.studio.it per",
    "La società Alfa S.p.A. Il resto",
    "La questione è stata decisa da Cons. Stato, sez. IV, che",
    "La Soc. Edilnord ha ricevuto",
    "Il parere del dr. Rossi conferma",
    "Pubblicato in Gazz. Uff. Serie generale",
])
def test_settled_never_ends_at_a_full_stop_a_reader_does_not_end_on(text):
    assert settled(text) == 0


@pytest.mark.parametrize("marker", ["10.", "IV.", "b."])
def test_a_list_marker_alone_is_never_an_end(marker):
    assert settled(f"Ecco le voci:\n{marker} Una voce") == len("Ecco le voci:")


def test_settled_ends_at_a_line_or_a_capital_after_a_sentence():
    assert settled("Prima frase. Seconda frase. Terza") == len("Prima frase. Seconda frase.")
    assert settled("Risulta che:\n- condanna;\n- pena ridotta") == len("Risulta che:\n- condanna;")


def test_a_chat_reply_arrives_a_sentence_at_a_time(tmp_path):
    texts, events, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [("text", GOOD + MORE)])
    assert len(texts) > 1 and "".join(texts) == GOOD + MORE
    assert log["streamed"] >= 1 and log["outcome"] == "done" and "firstTextS" in log
    assert events[-1] == {"type": "done"}


def test_a_sentence_the_checks_send_back_is_never_shown_and_the_repair_goes_on(tmp_path, judged):
    texts, _, log, model = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [
        ("text", GOOD + BAD + MORE),
        ("text", GOOD.split(". ")[0] + ". " + MORE)])
    visible = "".join(texts)
    assert "inesistente" not in visible
    assert visible == GOOD.strip() + " " + MORE
    assert log["held"] == ["reply_provenance"] and log["repairAttempts"] == {"reply_provenance": 1}
    repair = model.requests[1][-1]["content"]
    assert "L'avvocato legge già la tua risposta fino a" in repair and "non nominarlo" in repair
    assert model.requests[1][-2] == {"role": "assistant", "content": (GOOD + BAD + MORE).strip()}
    assert judged[-1] == visible


def test_when_the_repairs_run_out_the_verified_part_stays_and_the_voice_says_so(tmp_path):
    texts, events, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.",
                                      [("text", GOOD + BAD + MORE)] + [("text", BAD + MORE)] * 3)
    assert "inesistente" not in "".join(texts)
    assert texts[0].startswith("Il documento è una diffida")
    assert texts[-1].startswith("\n\n_([unverified_references] la parte della risposta già mostrata")
    assert log["outcome"] == "partial" and log["repairAttempts"]["reply_provenance"] == 2
    assert not any(e["type"] == "error" for e in events) and events[-1] == {"type": "done"}
    assert "inesistente" not in str([e for e in events if e["type"] == "evidence"])


def test_with_nothing_shown_a_bad_citation_still_ends_in_the_error(tmp_path):
    texts, events, log, _ = _streamed(tmp_path, "Spiegami l'istanza", [("text", BAD)] * 4)
    assert texts == [] and any(e["type"] == "error" for e in events) and log["outcome"] == "stuck"


def test_with_no_document_in_the_request_a_source_key_names_nothing_and_the_reply_goes_without_it(tmp_path):
    """fix13 Gemma 4, appalti-obligation_known: «ho rimosso i riferimenti [S1, p. 1] non corrispondenti» sent back
    twice for the key it named in saying it was gone, and the run ended stuck with the document done. The repair
    could only ask to take the key out (references.citation_guide); a named file is still the check's."""
    keyed = GOOD + "Ho tolto i riferimenti [S1, p. 1] che non corrispondevano [S2; S3, p. 2]. "
    texts, events, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [("text", keyed + MORE)])
    assert "".join(texts) == GOOD + "Ho tolto i riferimenti che non corrispondevano. " + MORE
    assert log["outcome"] == "done" and "repairAttempts" not in log and events[-1] == {"type": "done"}


def test_short_narration_before_a_tool_stays_private(tmp_path):
    preamble = "Adesso apro il documento e controllo i miei passaggi interni."
    assert len(preamble) < NARRATION_CHARS
    texts, _, log, _ = _streamed(tmp_path, "Qual è il credito?", [
        ("tools", [("read_document", {})], preamble), ("text", "Il credito è di 18.450,00 €.")])
    assert preamble not in "".join(texts) and "narrationShown" not in log


def test_a_check_on_long_narration_never_stops_the_tool_call_nor_spends_a_repair(tmp_path):
    narration = GOOD + BAD + "Apro ora il documento per controllare il credito."
    texts, _, log, model = _streamed(tmp_path, "Qual è il credito?", [
        ("tools", [("read_document", {})], narration), ("text", "Il credito è di 18.450,00 €.")])
    assert "inesistente" not in "".join(texts)
    assert "read_document" in str(model.requests[1]) and "repairAttempts" not in log and log["outcome"] == "done"


def test_after_a_document_edit_the_reply_comes_whole(tmp_path):
    edit = ("tools", [("update_block", {"page": 1, "block": 3,
                                        "content": {"type": "paragraph", "text": "In difetto, vie legali."}})])
    texts, _, log, _ = _streamed(tmp_path, "Accorcia l'ultima riga.", [edit, ("text", GOOD + MORE)])
    assert len(texts) == 1 and "streamed" not in log


def test_off_the_reply_comes_whole(tmp_path):
    events, log, _ = _run(tmp_path, "Spiegami cosa chiede il documento.", [("text", GOOD + MORE)], DOC,
                          model_type=Writing)
    assert [e["text"] for e in events if e["type"] == "text"] == [GOOD + MORE] and "streamed" not in log


def test_a_repair_shows_no_long_sentence_twice_with_its_list_marker_and_keeps_the_short_ones():
    draft = Draft({}, {}, live=True, before="Ecco.\n1. Prima frase lunga a sufficienza per essere una ripetizione.")
    assert draft.take("1. Prima frase lunga a sufficienza per essere una ripetizione.\nSì. Terza frase.") == (
        "\nSì. Terza frase.")


def test_a_repeat_is_a_whole_sentence_never_the_tail_of_another():
    shown = "Il credito matura interessi ai sensi del D.Lgs. 231/2002 dal giorno successivo alla scadenza del termine."
    other = "Anche la penale matura interessi ai sensi del D.Lgs. 231/2002 dal giorno successivo alla scadenza del termine."
    assert Draft({}, {}, live=True, before=shown).visible(other) == other
    cited = "Il documento [materiale.pdf, p. 1] conferma che il credito è dovuto per intero."
    assert Draft({}, {}, live=True, before=cited).visible(cited + " Quindi conviene agire.") == " Quindi conviene agire."


@pytest.mark.parametrize("before, text, joined", [
    ("Ecco i punti.", "## Sintesi\nTesto.", "Ecco i punti.\n\n## Sintesi\nTesto."),
    ("Ecco i punti.", "Poi il resto.", "Ecco i punti. Poi il resto."),
    ("Risulta che:\n- il credito è dovuto;", "Le spese non sono indicate.",
     "Risulta che:\n- il credito è dovuto;\n\nLe spese non sono indicate."),
    ("## Sintesi", "In conclusione conviene agire.", "## Sintesi\n\nIn conclusione conviene agire."),
    ("**Perché:**", "La Corte esclude il dolo.", "**Perché:**\n\nLa Corte esclude il dolo."),
])
def test_a_text_and_the_reply_before_are_set_apart_when_either_is_a_block(before, text, joined):
    assert Draft({}, {}, live=True, before=before).whole(text) == joined


def test_after_a_tool_call_the_next_text_is_a_new_paragraph():
    assert Draft({}, {}, live=True, before="Ho letto il documento.", apart=True).whole("Il credito è dovuto.") == (
        "Ho letto il documento.\n\nIl credito è dovuto.")


def test_english_after_italian_is_held_even_when_the_whole_reply_stays_mostly_italian(tmp_path):
    english = ("The deposit is kept by the party who receives it and it is returned at the end of the lease. "
               "The other party may ask for it back at any time if the contract is void. ")
    texts, _, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [
        ("text", GOOD + english * 3 + MORE), ("text", MORE)])
    assert "deposit" not in "".join(texts) and log["held"] == ["relanguage"]
    assert log["repairAttempts"] == {"relanguage": 1}
    assert "".join(texts) == GOOD.strip() + " " + MORE


def test_an_italian_reply_ending_in_an_english_quotation_is_not_rewritten(tmp_path):
    quoted = ("Nel testo originale in inglese la clausola recita: «The Tenant shall pay the rent to the Landlord on the "
              "first day of each month and the deposit shall be returned at the end of the lease.»")
    texts, _, log, _ = _streamed(tmp_path, "Cosa prevede la clausola 7?", [("text", GOOD + quoted)])
    assert "".join(texts) == GOOD + quoted and "repairAttempts" not in log and "held" not in log


MEMO = " ".join(f"La parte {i} del parere spiega con molti dettagli il fondamento giuridico della domanda di "
                f"pagamento rivolta alla società debitrice." for i in range(12))


@pytest.mark.parametrize("document", [DOC, None])
def test_a_long_explanation_shown_before_a_write_is_never_sent_back_as_a_memo(tmp_path, document):
    texts, _, log, _ = _streamed(tmp_path, "Scrivi un parere sulla richiesta di pagamento.", [
        ("tools", [("create_document", {"title": "Parere", "pages": [{"blocks": [
            {"type": "paragraph", "text": "Premessa."}]}]})], MEMO),
        ("text", "Ho scritto il parere nel documento.")], document)
    assert "La parte 3 del parere" in "".join(texts) and "".join(texts).endswith("\n\nHo scritto il parere nel documento.")
    assert "claims" not in log and "held" not in log and log["outcome"] == "done"


def test_a_memo_the_lawyer_has_not_read_is_still_sent_back_after_a_write(tmp_path):
    texts, _, log, _ = _streamed(tmp_path, "Scrivi un parere sulla richiesta di pagamento.", [
        ("tools", [("create_document", {"title": "Parere", "pages": [{"blocks": [
            {"type": "paragraph", "text": "Premessa."}]}]})]),
        ("text", MEMO), ("text", "Ho scritto il parere nel documento.")], None)
    assert "La parte 3 del parere" not in "".join(texts) and log["claims"] == ["memo_in_chat"]


def test_after_any_change_to_the_document_a_memo_in_the_chat_is_sent_back_unseen(tmp_path):
    texts, _, log, _ = _streamed(tmp_path, "Elimina l'ultima riga della diffida.", [
        ("tools", [("remove_block", {"page": 1, "block": 3})]), ("text", MEMO), ("text", "Fatto.")])
    assert "La parte 3 del parere" not in "".join(texts) and log["claims"] == ["memo_in_chat"]


def test_reading_the_document_a_long_explanation_streams_to_its_end(tmp_path):
    texts, _, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [("text", MEMO)])
    assert "held" not in log and "".join(texts) == MEMO and len(texts) > 3 and len(texts[-1]) < 300


def test_a_repair_that_never_passes_leaves_no_card_of_the_text_sent_back(tmp_path):
    _, events, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.", [
        ("text", GOOD + BAD + MORE), ("tools", [("read_document", {})])], max_steps=2)
    assert log["outcome"] == "step_limit"
    assert "inesistente" not in str([e for e in events if e["type"] == "evidence"])


def test_an_open_quotation_does_not_cost_a_look_at_every_token(monkeypatch):
    monkeypatch.setattr(progressive, "PROBE_EVERY_S", 3600.0)
    draft = Draft({}, {}, live=True)
    draft.add('Il cliente dice: "non ho ricevuto nulla. ' + "Una frase di prova abbastanza lunga. " * 20)
    assert draft.ready() is None
    looked = draft._looked
    draft.add("Altro testo. " * 50)
    assert draft.ready() is None and draft._looked == looked


NARRATION = GOOD + "Apro ora il documento per controllare con precisione il credito indicato nella fattura."


def test_an_english_reply_after_shown_italian_narration_is_still_rewritten(tmp_path):
    english = ("The deposit is kept by the party who receives it and it is returned at the end of the lease. "
               "The other party may ask for it back at any time if the contract is void.")
    texts, _, log, _ = _streamed(tmp_path, "Qual è il credito?", [
        ("tools", [("read_document", {})], NARRATION), ("text", english), ("text", MORE)])
    assert "deposit" not in "".join(texts) and log["repairAttempts"] == {"relanguage": 1}


def test_the_answer_after_a_tool_call_stays_a_new_paragraph_through_a_repair(tmp_path):
    texts, _, _, _ = _streamed(tmp_path, "Qual è il credito?", [
        ("tools", [("read_document", {})], NARRATION), ("text", BAD), ("text", MORE)])
    assert "".join(texts).endswith("entro cui pagare.\n\n" + MORE)


@pytest.mark.parametrize("heading", ["## 10. Quadro normativo", "### 3.10. Titolo", "**11.** Titolo"])
def test_a_numbered_heading_is_never_cut_after_its_number(heading):
    text = f"Premessa breve.\n\n{heading}\n\nL'art. 2043 c.c. dispone"
    assert text[:settled(text)].endswith(heading)


def test_the_answer_asked_for_without_tools_is_never_streamed(tmp_path):
    searches = [("tools", [("cerca_fonti", {"query": f"diffida {i}"})]) for i in range(7)]
    call = "<tool_call> <function=cerca_fonti> <parameter=query> diffida </parameter> </function> </tool_call>"
    shown, _, log, _ = _streamed(tmp_path, "Riassumi la diffida.", [*searches, ("text", GOOD + call)])
    assert log["outcome"] == "stuck" and log["answerNow"] is True
    assert "Edilnord" not in "".join(shown)


def test_an_atto_argued_in_the_chat_goes_back_once_into_the_document(tmp_path):
    texts, _, log, _ = _streamed(tmp_path, "Fammi l'atto.", [
        ("text", MEMO),
        ("tools", [("create_document", {"title": "Atto", "pages": [{"blocks": [
            {"type": "paragraph", "text": "Premessa."}]}]})]),
        ("text", "Ho scritto l'atto nel documento.")], None)
    assert "La parte 3 del parere" in "".join(texts) and "held" not in log
    assert log["followUps"] == ["in_writing"] and log["tools"] == {"create_document": 1}
