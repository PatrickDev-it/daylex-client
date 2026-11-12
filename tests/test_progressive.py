"""rfc/040: a chat reply reaches the lawyer a verified sentence at a time, and a sentence the checks send back never
does - not even after good ones."""

from __future__ import annotations

import re

import pytest
from test_runs import DOC, ScriptedModel, _run

from paperagent_server import hooks, progressive
from paperagent_server.llm import Completion
from paperagent_server.progressive import NARRATION_CHARS, Draft, settled

GOOD = ("Il documento è una diffida rivolta a Edilnord. Chiede il pagamento del credito indicato nella fattura. "
        "In mancanza del pagamento la parte annuncia che procederà per vie legali. "
        "La diffida non indica un termine preciso entro cui pagare. ")
BAD = "Il documento chiede anche una discussione orale [inesistente.pdf, p. 1]. "
MORE = "Conviene quindi chiedere alla controparte un termine scritto per il pagamento del credito."


class Writing(ScriptedModel):
    """Writes each text a few characters at a time, as llama-server streams it."""

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None):  # type: ignore[no-untyped-def]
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
])
def test_settled_never_ends_at_a_full_stop_a_reader_does_not_end_on(text):
    assert settled(text) == 0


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
        ("text", GOOD.split(". ")[0] + ". " + MORE)])  # the repair says the first sentence again
    visible = "".join(texts)
    assert "inesistente" not in visible
    assert visible == GOOD.strip() + " " + MORE
    assert log["held"] == 1 and log["repairAttempts"] == {"reply_provenance": 1}
    repair = model.requests[1][-1]["content"]
    assert "L'avvocato legge già la tua risposta fino a" in repair and "non nominarlo" in repair
    assert model.requests[1][-2] == {"role": "assistant", "content": (GOOD + BAD + MORE).strip()}
    # The continuation is judged after what the lawyer already reads, never alone.
    assert judged[-1] == visible


def test_when_the_repairs_run_out_the_verified_part_stays_and_the_voice_says_so(tmp_path):
    texts, events, log, _ = _streamed(tmp_path, "Spiegami cosa chiede il documento.",
                                      [("text", GOOD + BAD + MORE)] + [("text", BAD + MORE)] * 3)
    assert "inesistente" not in "".join(texts)
    assert texts[0].startswith("Il documento è una diffida")
    assert texts[-1].startswith("\n\n_([unverified_references] la parte della risposta già mostrata")
    assert log["outcome"] == "partial" and log["repairAttempts"]["reply_provenance"] == 2
    assert not any(e["type"] == "error" for e in events) and events[-1] == {"type": "done"}
    # The evidence card is the one of what is shown, never of the sentence sent back.
    assert "inesistente" not in str([e for e in events if e["type"] == "evidence"])


def test_with_nothing_shown_a_bad_citation_still_ends_in_the_error(tmp_path):
    texts, events, log, _ = _streamed(tmp_path, "Spiegami l'istanza", [("text", BAD)] * 4)
    assert texts == [] and any(e["type"] == "error" for e in events) and log["outcome"] == "stuck"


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


def test_a_repair_shows_no_long_sentence_twice_and_keeps_the_short_ones():
    draft = Draft({}, {}, live=True, before="1. Prima frase lunga a sufficienza per essere una ripetizione. Cfr.")
    draft.add("ignored")
    assert draft.take("1. Prima frase lunga a sufficienza per essere una ripetizione. Cfr. Terza frase.") == (
        "\n\n1.  Cfr. Terza frase.")


def test_a_text_that_opens_a_block_is_set_apart_from_the_reply_before():
    assert Draft({}, {}, live=True, before="Ecco i punti.").whole("## Sintesi\nTesto.") == (
        "Ecco i punti.\n\n## Sintesi\nTesto.")
    assert Draft({}, {}, live=True, before="Ecco i punti.").whole("Poi il resto.") == "Ecco i punti. Poi il resto."
