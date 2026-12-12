"""Claude's turn (rfc/113): the conductor on the API's side of the planner socket, the worker on the other.

The release criterion of rfc/113 is test_the_9b_never_reads_the_lawyers_message: with the planner on, no text of
the lawyer's message or history enters the 9B's messages, while Claude reads both as written.
"""

import asyncio
import contextlib
import dataclasses
import io
import json
import re
from contextlib import aclosing

import pytest
from test_config import DEPLOY
from test_runs import DOC, ScriptedModel, _para, _settings
from test_voice import speaking

from daylex_server.agent import planner_worker
from daylex_server.agent.catalog import BY_NAME, SYSTEM_PROMPT, TOOLS, brief
from daylex_server.agent.conductor import (
    LOOPED,
    SAID_KEY,
    SERVICE_ERROR,
    UNSEEN,
    Conductor,
    _message,
    asks,
    checked,
    copied,
    fingerprint,
    sections,
    seen,
)
from daylex_server.agent.public_task import PROMPT_BYTES, TURN_BUDGET, WORKER_MARGIN
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import RunState
from daylex_server.agent.scheduler import merged
from daylex_server.agent.variables import MALFORMED, NOTE_KEY, TAKEN, Variables, resolved, unclaimable, unknown
from daylex_server.casefile.fascicolo import Store
from daylex_server.client import Reply
from daylex_server.docsim import DocSim
from daylex_server.legal.library import Library
from daylex_server.protocol import ATTACHMENTS_MARKER, PlannerSelection

UNIX = pytest.mark.skipif(not hasattr(asyncio, "start_unix_server"), reason="the planner socket is a Unix one")
PROMPT = "Prepara la diffida per il ritardo PRIVATE_PROMPT_MARKER, come d'accordo ieri con il collega dello studio."
HISTORY = ({"role": "user", "text": "Il cliente è PRIVATE_HISTORY_MARKER."}, {"role": "assistant", "text": "Ricevuto."})
WRITE = "Scrivi una diffida di una pagina per il pagamento di una fattura scaduta, con un termine di quindici giorni."
WRITE_TASK = {"ricetta": "diffida", "obiettivo": WRITE}
UNDERSTOOD = "Vuoi una diffida per il ritardo nel pagamento: la scrivo nell'editor, di una pagina."
PLAN = ("piano", {"capito": UNDERSTOOD, "tipo": "lavoro", "passi": ["Scrivo la diffida"]})
ANSWER_PLAN = ("piano", {"capito": "Vuoi sapere l'importo del credito: lo cerco e te lo dico qui.", "tipo": "risposta",
                         "passi": ["Leggo il documento"]})
CREATED = ("tools", [("create_document", {"title": "Diffida", "pages": [
    {"title": "Diffida", "blocks": [_para("Spett.le Beta S.r.l., con la presente si diffida al pagamento entro "
                                          "quindici giorni, a costituzione in mora ai sensi dell'art. 1219 c.c.")]}]})])


class Claude:
    """The planner worker as the socket shows it: it reads the turn, makes `calls` one after the other, as Claude
    would, and replies `reply`; or ends the turn with `error`. A call named "text" is a piece of Claude's text."""

    def __init__(self, calls=(), reply="Ho finito.", error=None):
        self.calls, self.reply, self.error = list(calls), reply, error
        self.turns, self.results = [], []

    async def __call__(self, reader, writer):
        self.turns.append(json.loads(await reader.readline()))
        for name, arguments in self.calls:
            if name == "text":
                writer.write(json.dumps({"text": arguments}).encode() + b"\n")
                continue
            writer.write(json.dumps({"call": {"name": name, "input": arguments}}).encode() + b"\n")
            await writer.drain()
            self.results.append(json.loads(await reader.readline())["result"])
        writer.write(json.dumps({"error": self.error} if self.error else {"reply": self.reply}).encode() + b"\n")
        await writer.drain()
        writer.close()


class Routed(ScriptedModel):
    """The 9B when tasks run at the same time: each request answered by the words it holds, whichever comes first.
    `routes` maps words to the replies for the requests that hold them, the first that matches. With `last`, a
    request waits for one to run beside it, whichever task came first, and the one that holds `last` is answered
    once another has been (each for two seconds at most, when none runs beside it). `peak` is how many requests were
    being answered at once."""

    def __init__(self, routes, last=""):
        super().__init__([])
        self.routes, self.last = {words: list(replies) for words, replies in routes.items()}, last
        self.answering = self.peak = 0
        self.beside, self.answered = asyncio.Event(), asyncio.Event()

    async def stream(self, messages, *args, **kwargs):
        said = json.dumps(messages, ensure_ascii=False)
        self.answering += 1
        self.peak = max(self.peak, self.answering)
        if self.answering > 1:
            self.beside.set()
        try:
            for waited in [self.beside] * bool(self.last) + [self.answered] * bool(self.last and self.last in said):
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(waited.wait(), 2)
            for words, replies in self.routes.items():
                if words in said and replies:
                    self.script.insert(0, replies.pop(0))
                    break
            async for item in super().stream(messages, *args, **kwargs):
                yield item
        finally:
            self.answering -= 1
            self.answered.set()


def _turn(tmp_path, monkeypatch, claude, script=(), document=None, prompt=PROMPT, history=(), export_formats=(),
          app=None):
    """One turn of the conductor, `claude` answering on a real socket (none when None), the 9B from `script` (a
    model of its own when it is one) and the editor `DocSim(document)`, or `app(sim, name, args)`, each call the app
    gets: the turn's events, the 9B, the case files."""
    monkeypatch.chdir(tmp_path)  # a socket path short enough whatever tmp_path is
    settings = dataclasses.replace(_settings(tmp_path), planner_provider="claude", planner_socket="planner.sock")
    model = script if isinstance(script, ScriptedModel) else ScriptedModel(list(script))
    store = Store(settings.fascicoli_dir)
    manager = RunManager(settings, model, Library(settings.legal_db), store, today=lambda: "06/10/2026")  # type: ignore[arg-type]
    manager.capability = None
    speaking(manager)
    sim = DocSim(document)
    answer = app or (lambda sim, name, args: sim.execute(name, args))
    request = {"sessionId": "s1", "prompt": prompt, "document": document, "history": list(history),
               "attachments": [], "exportFormats": list(export_formats)}

    async def go():
        server = await asyncio.start_unix_server(claude, "planner.sock") if claude else None
        events = []
        try:
            async with aclosing(Conductor(manager).turn(request, "")) as stream:
                async for event in stream:
                    events.append(event)
                    if event["type"] == "tool_call" and (
                            result := answer(sim, event["name"], event["arguments"])) is not None:
                        manager.submit_tool_result("s1", event["id"], result)
        finally:
            if server:
                server.close()
        return [e for e in events if e["type"] != "ping"]

    return asyncio.run(go()), model, store


@UNIX
def test_the_9b_never_reads_the_lawyers_message(tmp_path, monkeypatch):
    claude = Claude([PLAN, ("scrivi_documento", {**WRITE_TASK, "passo": 1})], reply="Ho preparato la diffida.")
    events, model, store = _turn(tmp_path, monkeypatch, claude, [CREATED, ("text", "Ho scritto la diffida.")],
                                 history=HISTORY)
    # Claude reads the message and the history as written (rule 2 of AGENTS.md)...
    assert "PRIVATE_PROMPT_MARKER" in claude.turns[0]["prompt"] and "PRIVATE_HISTORY_MARKER" in claude.turns[0]["prompt"]
    # ...the 9B only the task Claude wrote.
    nine_b = json.dumps(model.requests, ensure_ascii=False)
    assert model.requests and "quindici giorni" in nine_b
    assert "PRIVATE_PROMPT_MARKER" not in nine_b and "PRIVATE_HISTORY_MARKER" not in nine_b
    # The app sees the 9B write as it happens, then the conductor reads the document back for the next task.
    calls = [e["name"] for e in events if e["type"] == "tool_call"]
    assert calls[0] == "create_document" and calls[-1] == "read_document"
    # Claude reads the outcome of the facts; a task that writes hands none of the 9B's words on, not even by name.
    result = claude.results[1]
    assert result == {"text": "Fatto. Documento creato e aperto nell'editor: 1 pagina.", "error": False}
    assert store.note("s1", NOTE_KEY) is None
    # The lawyer reads first what Claude understood, then its plan ticked off as the work goes, then its reply.
    shown = [e for e in events if e["type"] in ("text", "plan")]
    step = [{"text": "Scrivo la diffida", "state": state} for state in ("pending", "running", "done")]
    assert shown == [{"type": "text", "text": UNDERSTOOD + "\n\n"}, *({"type": "plan", "items": [s]} for s in step),
                     {"type": "text", "text": "Ho preparato la diffida."}]
    assert events[-1] == {"type": "done"}


@UNIX
def test_a_cards_digest_never_reaches_claude(tmp_path, monkeypatch):
    """What a card shows is what the tools read (rule 4): the app sends its digest for the 9B, marked as a card."""
    claude = Claude()
    history = (*HISTORY, {"role": "assistant", "text": "Norme citate: PRIVATE_CARD_MARKER.", "card": True})
    _turn(tmp_path, monkeypatch, claude, history=history, prompt="Ciao.")
    said = claude.turns[0]["prompt"]
    assert "PRIVATE_HISTORY_MARKER" in said and "PRIVATE_CARD_MARKER" not in said


@UNIX
def test_claude_knows_the_open_document_only_as_a_variable(tmp_path, monkeypatch):
    claude = Claude()
    events, model, _ = _turn(tmp_path, monkeypatch, claude, document=DOC, prompt="Ciao.")
    said = claude.turns[0]["prompt"]
    assert "{DOCUMENTO}: aperto nell'editor, 1 pagina" in said and "MESSAGGIO DELL'AVVOCATO\nCiao." in said
    assert all(private not in said for private in ("Edilnord", "18.450", "Diffida"))
    # The app shows the document's title where Claude names it.
    assert {"type": "variables", "values": {"DOCUMENTO": "Diffida Rossi contro Edilnord"}} in events
    assert not model.requests and events[-1] == {"type": "done"}


@UNIX
def test_values_claude_asks_for_are_found_kept_and_numbered_across_turns(tmp_path, monkeypatch):
    ask = {"ricetta": "domanda", "obiettivo": "Indica l'importo del credito richiesto.", "materiale": ["{DOCUMENTO}"],
           "valori": {"IMPORTO": "l'importo", "SCADENZA": "la scadenza", "DOC_GIUSTO": "il documento"}}
    claude = Claude([ANSWER_PLAN, ("leggi", ask)], reply="Il credito è di {IMPORTO}.")
    # A value the answer does not hold comes back empty, or as the word the 9B writes for nothing: neither is a value.
    script = [("text", "Il credito ammonta a 18.450,00 €.\n\nVuoi che prepari anche una diffida?"),
              ("text", json.dumps({"IMPORTO": "18.450,00 €", "SCADENZA": "null", "DOC_GIUSTO": ""}))]
    events, model, store = _turn(tmp_path, monkeypatch, claude, script, DOC)
    assert "il documento aperto" in json.dumps(model.requests[0], ensure_ascii=False)
    result = claude.results[1]
    assert "{RISPOSTA_1}" in result["text"] and "{IMPORTO}: trovato." in result["text"]
    assert all(f"{{{name}}}: la risposta non lo riporta." in result["text"] for name in ("SCADENZA", "DOC_GIUSTO"))
    assert "18.450" not in result["text"]
    kept = {"RISPOSTA_1": "Il credito ammonta a 18.450,00 €.", "IMPORTO": "18.450,00 €"}
    assert store.note("s1", NOTE_KEY) == kept
    values = {k: v for e in events if e["type"] == "variables" for k, v in e["values"].items()}
    reply = Reply(text=[e["text"] for e in events if e["type"] == "text"][-1], variables=values)
    assert reply.answer == "Il credito è di 18.450,00 €." and reply.history_text == "Il credito è di {IMPORTO}."
    # The next turn: Claude reads the names it has, and a new answer takes the next number.
    claude = Claude([ANSWER_PLAN, ("leggi", {"ricetta": "domanda", "obiettivo": "Indica la data della diffida.",
                                             "materiale": ["{DOCUMENTO}"]})])
    _turn(tmp_path, monkeypatch, claude, [("text", "La diffida non è datata.")], DOC)
    assert "VARIABILI GIÀ AVUTE\n{RISPOSTA_1}, {IMPORTO}" in claude.turns[0]["prompt"]
    assert "{RISPOSTA_2}" in claude.results[1]["text"]
    assert store.note("s1", NOTE_KEY) == kept | {"RISPOSTA_2": "La diffida non è datata."}


AMOUNT = {"ricetta": "domanda", "obiettivo": "Indica l'importo del credito richiesto.", "materiale": ["{DOCUMENTO}"],
          "valori": {"IMPORTO": "l'importo"}}
TERM = {"ricetta": "domanda", "obiettivo": "Indica entro quale data il credito va pagato.",
        "materiale": ["{DOCUMENTO}"], "valori": {"TERMINE": "la data entro cui pagare"}}
TWO_STEPS = ("piano", {**ANSWER_PLAN[1], "passi": ["Cerco l'importo", "Cerco il termine"]})
READINGS = {"IMPORTO: l'importo": [("text", json.dumps({"IMPORTO": "18.450,00 €"}))],
            "TERMINE: la data": [("text", json.dumps({"TERMINE": ""}))],
            "importo del credito": [("text", "Il credito ammonta a 18.450,00 €.")],
            "entro quale data": [("text", "La diffida non indica una data.")]}


def _plan_states(events):
    return [[item["state"] for item in e["items"]] for e in events if e["type"] == "plan"]


@UNIX
def test_readings_that_do_not_depend_on_each_other_run_at_the_same_time(tmp_path, monkeypatch):
    """rfc/115 §4: the readings of one call each on a slot of the model. Claude reads one outcome a task, its answers
    numbered in the order it wrote the tasks, though the first ended last."""
    claude = Claude([TWO_STEPS, ("leggi_insieme", {"compiti": [{**AMOUNT, "passo": 1}, {**TERM, "passo": 2}]})])
    model = Routed(READINGS, last="importo del credito")
    events, _, store = _turn(tmp_path, monkeypatch, claude, model, DOC)
    assert model.peak == 2 and len(model.requests) == 4
    # Each task in a slot of its own, the two in a row: llama-server decodes only such slots in one batch.
    assert sorted(model.slots) == [0, 0, 1, 1]
    assert claude.results[1] == {"error": False, "text": (
        "Compito 1: Fatto. Risposta: {RISPOSTA_1}. {IMPORTO}: trovato.\n"
        "Compito 2: Fatto. Risposta: {RISPOSTA_2}. {TERMINE}: la risposta non lo riporta.")}
    assert store.note("s1", NOTE_KEY) == {"RISPOSTA_1": "Il credito ammonta a 18.450,00 €.", "IMPORTO": "18.450,00 €",
                                          "RISPOSTA_2": "La diffida non indica una data."}
    assert _plan_states(events) == [["pending"] * 2, ["running"] * 2, ["done"] * 2]
    # One call each, the same readings never share the model.
    (apart := tmp_path / "apart").mkdir()
    claude = Claude([TWO_STEPS, ("leggi", AMOUNT), ("leggi", TERM)])
    model = Routed(READINGS)
    _turn(apart, monkeypatch, claude, model, DOC)
    assert model.peak == 1 and len(model.requests) == 4 and model.slots == [None] * 4
    assert ["{RISPOSTA_1}" in claude.results[1]["text"], "{RISPOSTA_2}" in claude.results[2]["text"]] == [True, True]


@UNIX
def test_each_reading_sent_with_others_is_admitted_and_ends_on_its_own(tmp_path, monkeypatch):
    two = [{**AMOUNT, "passo": 1}, {**TERM, "passo": 2}]
    claude = Claude([TWO_STEPS, ("leggi_insieme", {"compiti": two[:1]}),
                     ("leggi_insieme", {"compiti": [two[0], {**TERM, "obiettivo": "Indica"}]}),
                     ("leggi_insieme", {"compiti": [two[0], {**TERM, "valori": AMOUNT["valori"]}]}),
                     ("leggi_insieme", {"compiti": two})])
    model = Routed({**READINGS, "entro quale data": [("error", "boom")] * 3})
    events, _, _ = _turn(tmp_path, monkeypatch, claude, model, DOC)
    results = claude.results[1:]
    assert [r["error"] for r in results] == [True, True, True, False]
    assert results[0]["text"].startswith("`compiti` vuole da 2 a 3 compiti")
    assert results[1]["text"].startswith("Compito 2: `obiettivo` vuole una frase")
    assert results[2]["text"] == "Compito 2: `valori` chiede un nome che un altro compito chiede già: IMPORTO."
    # A task that fails leaves the other its answer, and each its step.
    assert results[3]["text"] == ("Compito 1: Fatto. Risposta: {RISPOSTA_1}. {IMPORTO}: trovato.\n"
                                  "Compito 2: Non completato: il servizio non ha risposto.")
    assert _plan_states(events)[-1] == ["done", "failed"]


def test_streams_merged_end_together_when_one_fails():
    closed = []

    async def stream(name, fails=False):
        try:
            yield name
            await asyncio.sleep(0 if fails else 30)
            raise ValueError(name)
        finally:
            closed.append(name)

    async def go():
        got = []
        with pytest.raises(ValueError, match="b"):
            async with aclosing(merged([stream("a"), stream("b", fails=True)])) as events:
                async for event in events:
                    got.append(event)
        return got

    assert sorted(asyncio.run(go())) == ["a", "b"] and sorted(closed) == ["a", "b"]


@UNIX
def test_a_reply_closed_on_a_loop_hands_none_of_its_words_on(tmp_path, monkeypatch):
    """task_bench verifica_notifica (rfc/115): the two paragraphs the 9B wrote in turn to max_tokens reached the
    lawyer as a note of 13.000 characters. Claude reads that the answer was dropped, and asks again."""
    ask = {"ricetta": "domanda", "obiettivo": "Indica l'importo del credito richiesto.", "materiale": ["{DOCUMENTO}"]}
    claude = Claude([ANSWER_PLAN, ("leggi", ask)])
    turn = "Il credito ammonta a 18.450,00 €.\n\nNo, va verificato di nuovo.\n\n"
    _, _, store = _turn(tmp_path, monkeypatch, claude, [("text", turn * 9, "length", turn)], DOC)
    assert claude.results[1] == {"text": f"Non completato: {LOOPED}.", "error": True}
    assert store.note("s1", NOTE_KEY) is None


@UNIX
def test_a_task_that_copies_the_lawyer_or_names_what_is_not_there_never_reaches_the_9b(tmp_path, monkeypatch):
    summary = {"ricetta": "riassunto", "obiettivo": "Riassumi il documento."}
    claude = Claude([("leggi", summary), PLAN,
                     ("leggi", {"ricetta": "domanda", "obiettivo": PROMPT}),
                     ("leggi", {**summary, "materiale": ["{DOC_3}"]}),
                     ("scrivi_documento", {**WRITE_TASK, "valori": {"TOTALE": "il totale"}}),
                     ("leggi", {**summary, "valori": {"DOMANDA_9": "x"}}),
                     ("modifica_documento", {"ricetta": "modifica", "obiettivo": "Aggiungi la firma in fondo."}),
                     ("leggi", {**summary, "ricetta": "diffida"}), ("leggi", {**summary, "materiale": ["la fattura"]}),
                     ("leggi", {**summary, "obiettivo": "Riassumi"}), ("cancella_tutto", {})])
    events, model, _ = _turn(tmp_path, monkeypatch, claude)
    results = [claude.results[0], *claude.results[2:]]
    assert [r["error"] for r in results] == [True] * 10
    texts = [r["text"] for r in results]
    assert texts[0].startswith("Prima chiama piano")
    assert "ripete le parole dell'avvocato" in texts[1] and "{DOC_3}" in texts[2] and "solo con leggi" in texts[3]
    assert "DOMANDA_9" in texts[4] and "Non c'è un documento aperto" in texts[5]
    # A recipe of another kind of task, material that is not a variable, a goal too short to say what to deliver.
    assert texts[6].startswith("`ricetta` vuole una di queste: domanda, riassunto,") and "diffida" not in texts[6]
    assert "`materiale` vuole solo variabili" in texts[7] and "la fattura" in texts[7]
    assert texts[8].startswith("`obiettivo` vuole una frase")
    assert texts[9] == "Strumento sconosciuto: cancella_tutto."
    assert not model.requests and not [e for e in events if e["type"] == "tool_call"]


@UNIX
def test_app_actions_reach_the_app_as_they_are_and_a_new_document_is_read_back(tmp_path, monkeypatch):
    def app(sim, name, args):
        if name == "nuovo_documento":
            sim.execute("create_document", {"title": "Senza titolo", "pages": [{"title": "Pagina 1",
                                                                                "blocks": [_para("Bozza.")]}]})
            return {"ok": True}
        return {"ok": True} if name in BY_NAME else sim.execute(name, args)

    claude = Claude([("mostra", {"area": "conversazioni", "visibile": False, "passo": 1}), ("nuovo_documento", {}), PLAN,
                     ("modifica_documento", {"ricetta": "modifica", "materiale": ["{DOCUMENTO}"],
                                             "obiettivo": "Aggiungi in fondo il paragrafo «Distinti saluti.»."}),
                     ("esporta", {"formato": "docx"}), ("esporta", {"formato": "xlsx"}), ("esporta", {"formato": "pdf"})])
    insert = ("tools", [("insert_block", {"page": 1, "position": 2, "block": _para("Distinti saluti.")})])
    events, _, _ = _turn(tmp_path, monkeypatch, claude, [insert, ("text", "Fatto.")], export_formats=("docx",), app=app)
    calls = [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call"]
    # An action in the app needs no plan, and reaches the app without the step it works on.
    assert calls[:3] == [("mostra", {"area": "conversazioni", "visibile": False}), ("nuovo_documento", {}),
                         ("read_document", {})]
    assert ("export_file", {"format": "docx"}) in calls and ("export_pdf", {}) in calls
    assert not any(name == "export_file" and args == {"format": "xlsx"} for name, args in calls)
    results = claude.results[:2] + claude.results[3:]
    assert results[0] == {"text": "Fatto.", "error": False} and results[1] == {"text": "Fatto.", "error": False}
    assert not results[2]["text"].startswith("Non c'è un documento aperto")
    assert results[4] == {"text": "Questa versione dell'app non salva in formato xlsx.", "error": True}


@UNIX
@pytest.mark.parametrize("claude", [Claude(error="rate_limit"), None])
def test_without_claude_the_turn_is_a_service_error_and_the_9b_never_stands_in(tmp_path, monkeypatch, claude):
    events, model, _ = _turn(tmp_path, monkeypatch, claude)
    assert events == [{"type": "error", "message": SERVICE_ERROR}] and not model.requests


@UNIX
def test_a_plan_that_only_answers_changes_nothing_and_the_9bs_question_reaches_the_lawyer(tmp_path, monkeypatch):
    replanned = ("piano", {**PLAN[1], "passi": ["Leggo il documento", "Scrivo la diffida"]})
    claude = Claude([ANSWER_PLAN, ("scrivi_documento", WRITE_TASK), ("nuovo_documento", {}), replanned,
                     ("scrivi_documento", {**WRITE_TASK, "passo": 2})])
    script = [CREATED, ("text", "Ho scritto la diffida.\n\nQual è la data di scadenza della fattura?")]
    events, _, store = _turn(tmp_path, monkeypatch, claude, script)
    assert all(r["error"] and "Il tuo piano è una risposta" in r["text"] for r in claude.results[1:3])
    assert claude.results[3] == {"text": "Passi aggiornati. Indica `passo` in ogni chiamata.", "error": False}
    result = claude.results[4]["text"]
    assert "{DOMANDA_1}" in result and "Qual è" not in result and "NOTA" not in result
    assert store.note("s1", NOTE_KEY) == {"DOMANDA_1": "Qual è la data di scadenza della fattura?"}
    # What Claude understood is said once; a plan made again keeps the steps already done.
    texts = [e["text"] for e in events if e["type"] == "text"]
    assert len(texts) == 2 and texts[0].startswith("Vuoi sapere l'importo")
    assert [e["items"] for e in events if e["type"] == "plan"][-1] == [
        {"text": "Leggo il documento", "state": "pending"}, {"text": "Scrivo la diffida", "state": "done"}]


@UNIX
def test_claude_reads_back_only_its_own_words_and_never_the_names_of_the_files(tmp_path, monkeypatch):
    claude = Claude([PLAN, ("scrivi_documento", {**WRITE_TASK, "passo": 1})], reply="Ho preparato la diffida.")
    _turn(tmp_path, monkeypatch, claude, [CREATED, ("text", "Fatto.")])
    assert all(re.fullmatch("[0-9a-f]{24}", f) for f in store_note(tmp_path, SAID_KEY))  # fingerprints, no text
    # The app sends the turn back as it shows it: the prompt with its files' line, Claude's words with others'.
    words = f"{UNDERSTOOD}\n\nHo preparato la diffida.\n\nIl cliente PRIVATE_9B_MARKER deve 18.450 €.\n\n_Interrotto._"
    history = ({"role": "user", "text": f"Prepara la diffida.{ATTACHMENTS_MARKER}`PRIVATE_FILE_MARKER.pdf`"},
               {"role": "assistant", "text": words})
    claude = Claude()
    _turn(tmp_path, monkeypatch, claude, prompt="Grazie.", history=history)
    said = claude.turns[0]["prompt"]
    assert f"Avvocato: Prepara la diffida.\n\nTu: {UNDERSTOOD}\n\nHo preparato la diffida.\n\n{UNSEEN}\n\n" in said
    assert all(private not in said for private in ("PRIVATE_9B_MARKER", "PRIVATE_FILE_MARKER", "Interrotto"))


@UNIX
def test_claudes_words_reach_the_app_as_claude_writes_them_and_are_said_once(tmp_path, monkeypatch):
    """rfc/114: each piece as Claude writes it, a call between two runs of them keeps them apart, the reply already
    shown is not said again, and what streamed is Claude's in the history of the next turn."""
    claude = Claude([("text", "Scrivo "), ("text", "la diffida."), PLAN, ("scrivi_documento", {**WRITE_TASK,
                     "passo": 1}), ("text", "Ho preparato "), ("text", "la diffida.")], reply="Ho preparato la diffida.")
    events, _, _ = _turn(tmp_path, monkeypatch, claude, [CREATED, ("text", "Fatto.")])
    texts = [e["text"] for e in events if e["type"] == "text"]
    assert texts == ["Scrivo ", "la diffida.", "\n\n", UNDERSTOOD + "\n\n", "Ho preparato ", "la diffida."]
    assert events[-1] == {"type": "done"}
    assert {fingerprint("Scrivo la diffida."), fingerprint("Ho preparato la diffida.")} <= set(
        store_note(tmp_path, SAID_KEY))


def store_note(tmp_path, key):
    return Store(_settings(tmp_path).fascicoli_dir).note("s1", key)


def test_the_history_keeps_of_the_assistant_only_what_claude_wrote():
    said = {fingerprint("Ho letto le fatture.")}
    history = [{"role": "user", "text": f"Riassumi.{ATTACHMENTS_MARKER}`fattura_rossi.pdf`"},
               {"role": "assistant", "text": "Il debitore è Mario Rossi.\n\nAltro.\n\n  Ho letto   le fatture.\n"},
               {"role": "assistant", "text": "Mario Rossi deve 18.450 €."}]
    assert seen(history, said) == [{"role": "user", "text": "Riassumi."},
                                   {"role": "assistant", "text": f"{UNSEEN}\n\nHo letto   le fatture."},
                                   {"role": "assistant", "text": UNSEEN}]


def test_the_9bs_closing_question_is_set_apart_and_an_offer_dropped():
    assert asks("Il credito è di 18 €.\n\nQual è la data della notifica?") == ("Il credito è di 18 €.",
                                                                              "Qual è la data della notifica?")
    assert asks("Il credito è di 18 €.\n\nVuoi che prepari una diffida?") == ("Il credito è di 18 €.", "")
    assert asks("Se vuoi, posso aggiungere gli interessi?") == ("", "")
    assert asks("È scaduto? Sì, il 3 marzo.") == ("È scaduto? Sì, il 3 marzo.", "")
    assert asks("") == ("", "")


def test_a_reply_written_as_a_json_object_reads_as_its_parts():
    # task_bench analisi_citazione (rfc/115): the lawyer read «{"domande": "1. …", "motivi": …}», braces and all.
    reply = json.dumps({"domande": "1. Risoluzione.", "punti_deboli": ["Prova del danno.", "Termini."]},
                       ensure_ascii=False)
    shown = "### Domande\n1. Risoluzione.\n\n### Punti deboli\n- Prova del danno.\n- Termini."
    assert sections(reply) == shown and sections(f"```json\n{reply}\n```") == shown
    # One part is the reply, and its key no title of it.
    assert sections('{"risposta": "Il credito è di 18.450,00 €."}') == "Il credito è di 18.450,00 €."
    for plain in ("Il credito è di 18.450,00 €.", "{DOC_1} è una fattura.", '{"esito": {"ok": true}}', "{}"):
        assert sections(plain) == plain


def test_claude_reads_how_many_points_of_the_check_are_open_never_which():
    state = RunState(messages=[], checklist=[{"status": "fixed"}, {"status": "open"}, {"status": "unknown"}],
                     support=[("Cass. 1/2020", [{"verdict": "contraddetto", "sentence": "x"}], [{}], [])])
    assert checked(state, "VERIFICA_1") == ("Controllo del lavoro: {VERIFICA_1} (punti della critica ancora aperti: "
                                            "2 su 3; attribuzioni ai precedenti da rivedere: 2).")
    assert checked(RunState(messages=[]), "VERIFICA_2") == "Controllo del lavoro: {VERIFICA_2}."


def test_a_task_copies_the_lawyer_only_with_ten_words_in_a_row_outside_quotes():
    said = ["Scrivi una diffida a Mario Rossi per le fatture allegate entro quindici giorni dalla ricezione.",
            "Nella diffida scrivi: «il pagamento dovrà avvenire entro quindici giorni dalla ricezione della presente "
            "comunicazione scritta»."]
    assert copied("Ecco: scrivi una diffida a Mario Rossi per le fatture allegate entro quindici giorni.", said)
    assert not copied("Scrivi una diffida a Mario Rossi per le fatture {DOC_1} e {DOC_2}.", said)
    assert not copied("Aggiungi la frase «il pagamento dovrà avvenire entro quindici giorni dalla ricezione della "
                      "presente comunicazione scritta».", said)


def test_variables_keep_their_names_and_the_server_numbers_its_own():
    variables = Variables.loaded({"RISPOSTA_1": "a", "RISPOSTA_3": "b", "NOTA_2": "c", "bad": "x", "TOTALE": 7,
                                  "DOC_1": "f.pdf"})
    assert variables.values == {"RISPOSTA_1": "a", "RISPOSTA_3": "b", "NOTA_2": "c", "DOC_1": "f.pdf"}
    assert variables.numbered("RISPOSTA", "d") == "RISPOSTA_4" and variables.numbered("NOTA", "e") == "NOTA_3"
    variables.put("DOCUMENTO", "Diffida")
    assert variables.kept() == {"RISPOSTA_1": "a", "RISPOSTA_3": "b", "NOTA_2": "c", "RISPOSTA_4": "d", "NOTA_3": "e"}
    # Claude's to give: any well-formed name the server does not give itself. A name refused costs the turn a round
    # trip (task_bench domanda_importo, rfc/115), and `DOC_FATTURA`, refused for its first letters, collides with none.
    assert [unclaimable(n) for n in ("TOTALE", "DATA_UDIENZA", "DOC_FATTURA", "DOCUMENTO_GIUSTO", "RISPOSTA_BREVE")
            ] == [None] * 5
    assert [unclaimable(n) for n in ("DOC_1", "DOCUMENTO", "RISPOSTA_2", "NOTA_1", "DOMANDA_1", "VERIFICA_1")
            ] == [TAKEN] * 6
    assert [unclaimable(n) for n in ("totale", "T", "TOTALE FATTURA", "{TOTALE}", "A" * 33)] == [MALFORMED] * 5
    assert unknown("{A1} e {B2} e {A1}, {x}", {"B2": "v"}) == ["A1"]
    assert resolved("Totale {B2}, {A1}.", {"B2": "18 €"}) == "Totale 18 €, {A1}."


def test_the_brief_names_the_material_and_never_shows_it():
    cards = [{"index": 1, "kind": "fattura", "pages": 2, "name": "fattura_rossi.pdf"}]
    said = brief("Riassumi.", [{"role": "user", "text": "Ciao."}, {"role": "assistant", "text": "Eccomi."}], cards,
                 DOC, {"TOTALE": "18 €"})
    assert said == ("CONVERSAZIONE FINORA\nAvvocato: Ciao.\n\nTu: Eccomi.\n\nMATERIALE\n{DOC_1}: fattura, 2 pagine\n"
                    "{DOCUMENTO}: aperto nell'editor, 1 pagina\n\nVARIABILI GIÀ AVUTE\n{TOTALE}\n\n"
                    "MESSAGGIO DELL'AVVOCATO\nRiassumi.")


@pytest.mark.parametrize(("line", "parsed"), [
    (b'{"call":{"name":"leggi","input":{"ricetta":"domanda"}}}\n', ("call", {"name": "leggi", "input": {"ricetta": "domanda"}})),
    (b'{"reply":"Fatto."}\n', ("reply", "Fatto.")),
    (b'{"text":"Leggo "}\n', ("text", "Leggo ")),
    (b'{"text":1}\n', ("error", "unreadable")),
    (b'{"error":"rate_limit"}\n', ("error", "rate_limit")),
    (b'{"call":{"name":"leggi"}}\n', ("error", "unreadable")),
    (b'{"reply":"a","error":"b"}\n', ("error", "unreadable")),
    (b"", ("error", "unreadable")),
    (b"not json\n", ("error", "unreadable")),
])
def test_each_worker_line_is_a_call_a_reply_or_an_error(line, parsed):
    assert _message(line) == parsed


def test_every_tool_is_named_once_and_the_prompt_names_every_tool():
    assert len(BY_NAME) == len(TOOLS)
    assert all(re.search(rf"\b{name}\b", SYSTEM_PROMPT) for name in BY_NAME)


def _profiles(tmp_path, profiles):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(profiles), encoding="utf-8")
    return str(path)


def test_only_the_hosts_personal_login_plans(tmp_path):
    from agent_providers.claude_code import ClaudeCodeLogin

    personal = {"auth": "personal", "model": "claude-opus-5-5"}
    path = _profiles(tmp_path, {"": personal, "other": personal, "third": {"provider": "codex", "model": "m"}})
    assert planner_worker.login(path, "home", "", None) == ClaudeCodeLogin(
        "claude-opus-5-5", "home", "high", SYSTEM_PROMPT, "daylex-planner", PROMPT_BYTES,
        timeout=TURN_BUDGET - WORKER_MARGIN)
    chosen = PlannerSelection(model="claude-sonnet-5-5", effort="medium")
    assert planner_worker.login(path, "home", "", chosen).model == "claude-sonnet-5-5"
    for holder in ("other", "third", "missing"):
        with pytest.raises(planner_worker.ProfileError):
            planner_worker.login(path, "home", holder, None)
    with pytest.raises(planner_worker.ProfileError):
        planner_worker.login(_profiles(tmp_path, {"": {"auth": "personal", "model": "opus"}}), "home", "", None)


def test_the_shipped_profile_names_a_full_model_id(tmp_path):
    shipped = re.search(r"""'(\{"":.*?\})' > /etc/daylex/planner-profiles\.json""",
                        (DEPLOY / "install.sh").read_text(encoding="utf-8"))
    path = tmp_path / "profiles.json"
    path.write_text(shipped.group(1), encoding="utf-8")
    assert planner_worker.login(str(path), "", "", None).model.startswith("claude-")


LOGIN = planner_worker.login


class FakeLogin:
    """Claude as the worker's login shows it: each of `calls` through the worker's relay, a "text" one as a piece of
    its text, then `answer`."""

    def __init__(self, calls=(), answer="Ho finito.", failure=None):
        self.calls, self.answer, self.failure = calls, answer, failure
        self.seen = []

    async def converse(self, prompt, tools, call, *, max_turns, on_text=None):
        self.seen.append((prompt, [t.name for t in tools], max_turns))
        if self.failure:
            raise self.failure
        for name, arguments in self.calls:
            if name == "text":
                on_text(arguments)
                continue
            self.seen.append(await call(name, arguments))
        return self.answer


def _worker(monkeypatch, capsys, stdin, login=None, credentials="creds"):
    """The worker's lines for `stdin`, run as the socket unit runs it."""
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(stdin)))
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", credentials)
    monkeypatch.setattr(planner_worker, "login", LOGIN if login is None else lambda *args: login)
    planner_worker.main()
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


def test_the_worker_relays_each_call_and_ends_with_the_reply(monkeypatch, capsys):
    from agent_providers.claude_code import ToolResult

    login = FakeLogin([("text", "Leggo. "), ("leggi", {"ricetta": "riassunto", "obiettivo": "Riassumi {DOC_1}."}), ("text", "Ecco il riassunto: "),
                       ("text", "{RISPOSTA_1}")], answer="Ecco il riassunto: {RISPOSTA_1}")
    request = json.dumps({"holder": "", "prompt": "MESSAGGIO DELL'AVVOCATO\nRiassumi."}).encode() + b"\n"
    result = json.dumps({"result": {"text": "Fatto. Risposta: {RISPOSTA_1}.", "error": False}}).encode() + b"\n"
    # Claude's text goes to the API as Claude writes it (rfc/114), each piece in its place among the calls.
    assert _worker(monkeypatch, capsys, request + result, login) == [
        {"text": "Leggo. "}, {"call": {"name": "leggi", "input": {"ricetta": "riassunto", "obiettivo": "Riassumi {DOC_1}."}}},
        {"text": "Ecco il riassunto: "}, {"text": "{RISPOSTA_1}"}, {"reply": "Ecco il riassunto: {RISPOSTA_1}"}]
    assert login.seen == [("MESSAGGIO DELL'AVVOCATO\nRiassumi.", [t.name for t in TOOLS], planner_worker.MAX_TURNS),
                          ToolResult("Fatto. Risposta: {RISPOSTA_1}.", False)]


def test_the_worker_answers_each_failure_with_a_reason_safe_to_log(monkeypatch, capsys):
    """The unit sends the worker's stderr nowhere: its last line alone carries the reason to the API."""
    from agent_providers import Failure, ProviderError

    request = json.dumps({"holder": "", "prompt": "Ciao."}).encode() + b"\n"
    assert _worker(monkeypatch, capsys, request, FakeLogin(failure=ProviderError(Failure.RATE_LIMIT))) == [
        {"error": "rate_limit"}]
    assert _worker(monkeypatch, capsys, request, credentials="") == [{"error": "profile"}]
    assert _worker(monkeypatch, capsys, request) == [{"error": "profile"}]  # no profile in the credentials
    for invalid in (b"not a request\n", b'{"holder": "", "prompt": ""}\n', b'{"holder": "", "prompt": "x", "y": 1}\n',
                    b'{"holder": "", "prompt": "x", "selection": {"model": "private-name", "effort": "high"}}\n',
                    request[:-1]):
        assert _worker(monkeypatch, capsys, invalid, FakeLogin()) == [{"error": "request"}], invalid
    # The API gone mid-turn: nothing left to answer.
    login = FakeLogin([("leggi", {"ricetta": "riassunto", "obiettivo": "Riassumi."})])
    assert _worker(monkeypatch, capsys, request, login) == [{"call": {"name": "leggi", "input": {"ricetta": "riassunto", "obiettivo": "Riassumi."}}}]
    bad = json.dumps({"result": {"text": "x"}}).encode() + b"\n"
    assert len(_worker(monkeypatch, capsys, request + bad, FakeLogin([("leggi", {"ricetta": "riassunto", "obiettivo": "Riassumi."})]))) == 1
