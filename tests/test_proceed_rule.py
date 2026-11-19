"""rfc/045 R: a bare order to go ahead on a line the chat already holds is written work, decided in code."""
import asyncio
from types import SimpleNamespace

from paperagent_server.agent.hooks import GO_AHEAD_NOTE, IN_WRITING_NOTE, _in_writing
from paperagent_server.agent.intents import proceeds
from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from paperagent_server.kit.llm import Completion

LINE = [{"role": "user", "text": "cosa dice la sentenza sull'aggravante?"},
        {"role": "assistant", "text": "La Corte la fonda sul numero dei colpi e sulla durata dell'azione."},
        {"role": "user", "text": "ok, e se sostenessimo che l'imputato agiva in uno stato allucinatorio preesistente, "
                                 "con intenzione ma senza dolo?"},
        {"role": "assistant", "text": "La tesi ha due punti deboli: la perizia e l'assenza di una via intermedia."}]
OFFER = [{"role": "user", "text": "riassumimi il decreto"},
         {"role": "assistant", "text": "Il decreto ingiunge 38.400 euro. Vuoi che prepari l'opposizione?"}]
NO_LINE = [{"role": "user", "text": "cosa dice la documentazione"},
           {"role": "assistant", "text": "La sentenza condanna l'imputato all'ergastolo."}]


def test_a_bare_order_to_go_ahead_on_a_discussed_line_is_written_work() -> None:
    for request in ("ok procedi con quello che ti ho detto", "ok procedi", "vai, scrivilo", "fallo come ti ho detto",
                    "perfetto, procedi su quella linea", "va bene, mettilo per iscritto"):
        assert proceeds(request, LINE), request
    assert proceeds("ok procedi", OFFER)  # the reply offered the draft


def test_an_order_that_stays_in_the_chat_or_points_nowhere_is_not() -> None:
    for request in ("procedi pure a spiegarmi", "vai avanti con la spiegazione", "ok grazie", "procedo io?",
                    "procedi?", "ok procedi ma prima dimmi cosa ne pensi", "non scrivere ancora, procedi con l'analisi",
                    "procedi con la memoria difensiva ex art. 493 c.p.p. per l'udienza del 12 marzo davanti alla Corte "
                    "d'Assise d'appello di Ancona, sezione prima, con i tre motivi"):
        assert not proceeds(request, LINE), request
    assert not proceeds("ok procedi con quello che ti ho detto", NO_LINE)
    assert not proceeds("ok procedi con quello che ti ho detto", [])


def _hook(request: str, history: list, text: str) -> list:
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], request=request,
                proceeds=proceeds(request, history))
    run = Run(plan, RunState(messages=[]), RunMetrics(), Session("s"))

    async def check() -> list:
        return [e async for e in _in_writing(SimpleNamespace(), run, Completion(text=text))]
    return asyncio.run(check())


def test_the_go_ahead_answered_with_a_question_is_sent_to_the_document() -> None:
    asked = "Se intendi che proceda a redigere un documento, dimmi quale atto vuoi e per quale fase."
    notes = _hook("ok procedi con quello che ti ho detto", LINE, asked)
    assert len(notes) == 1 and notes[0].note == GO_AHEAD_NOTE != IN_WRITING_NOTE
    assert _hook("ok procedi con quello che ti ho detto", NO_LINE, asked) == []  # no line: the model decides
    assert _hook("procedi?", LINE, asked) == []
