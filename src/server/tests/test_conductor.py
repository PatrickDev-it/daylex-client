"""Claude's turn (rfc/113): the conductor on the API's side of the planner socket, the worker on the other.

The release criterion of rfc/113 is test_the_9b_never_reads_the_lawyers_message: with the planner on, no text of
the lawyer's message or history enters the 9B's messages, while Claude reads both as written.
"""

import asyncio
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
from daylex_server.agent.conductor import SERVICE_ERROR, Conductor, _message, copied
from daylex_server.agent.public_task import PROMPT_BYTES, TURN_BUDGET, WORKER_MARGIN
from daylex_server.agent.runs import RunManager
from daylex_server.agent.variables import NOTE_KEY, Variables, claimable, resolved, unknown
from daylex_server.casefile.fascicolo import Store
from daylex_server.client import Reply
from daylex_server.docsim import DocSim
from daylex_server.legal.library import Library
from daylex_server.protocol import PlannerSelection

UNIX = pytest.mark.skipif(not hasattr(asyncio, "start_unix_server"), reason="the planner socket is a Unix one")
PROMPT = "Prepara la diffida per il ritardo PRIVATE_PROMPT_MARKER, come d'accordo ieri con il collega dello studio."
HISTORY = ({"role": "user", "text": "Il cliente è PRIVATE_HISTORY_MARKER."}, {"role": "assistant", "text": "Ricevuto."})
WRITE = "Scrivi una diffida di una pagina per il pagamento di una fattura scaduta, con un termine di quindici giorni."
CREATED = ("tools", [("create_document", {"title": "Diffida", "pages": [
    {"title": "Diffida", "blocks": [_para("Spett.le Beta S.r.l., con la presente si diffida al pagamento entro "
                                          "quindici giorni, a costituzione in mora ai sensi dell'art. 1219 c.c.")]}]})])


class Claude:
    """The planner worker as the socket shows it: it reads the turn, makes `calls` one after the other, as Claude
    would, and replies `reply`; or ends the turn with `error`."""

    def __init__(self, calls=(), reply="Ho finito.", error=None):
        self.calls, self.reply, self.error = list(calls), reply, error
        self.turns, self.results = [], []

    async def __call__(self, reader, writer):
        self.turns.append(json.loads(await reader.readline()))
        for name, arguments in self.calls:
            writer.write(json.dumps({"call": {"name": name, "input": arguments}}).encode() + b"\n")
            await writer.drain()
            self.results.append(json.loads(await reader.readline())["result"])
        writer.write(json.dumps({"error": self.error} if self.error else {"reply": self.reply}).encode() + b"\n")
        await writer.drain()
        writer.close()


def _turn(tmp_path, monkeypatch, claude, script=(), document=None, prompt=PROMPT, history=(), export_formats=(),
          app=None):
    """One turn of the conductor, `claude` answering on a real socket (none when None), the 9B from `script` and
    the editor `DocSim(document)`, or `app(sim, name, args)`, each call the app gets: the turn's events, the 9B, the
    case files."""
    monkeypatch.chdir(tmp_path)  # a socket path short enough whatever tmp_path is
    settings = dataclasses.replace(_settings(tmp_path), planner_provider="claude", planner_socket="planner.sock")
    model = ScriptedModel(list(script))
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
    claude = Claude([("scrivi_documento", {"compito": WRITE})], reply="Ho preparato la diffida.")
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
    # Claude reads the outcome and the names of the 9B's words, never the words.
    result, = claude.results
    assert not result["error"] and result["text"].startswith("Fatto.")
    assert "Documento creato e aperto nell'editor: 1 pagina." in result["text"] and "{NOTA_1}" in result["text"]
    assert "Ho scritto" not in result["text"]
    assert store.note("s1", NOTE_KEY) == {"NOTA_1": "Ho scritto la diffida."}
    assert events[-2:] == [{"type": "text", "text": "Ho preparato la diffida."}, {"type": "done"}]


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
    ask = {"compito": "Indica l'importo del credito che {DOCUMENTO} richiede.", "valori": {"IMPORTO": "l'importo"}}
    claude = Claude([("leggi", ask)], reply="Il credito è di {IMPORTO}.")
    script = [("text", "Il credito ammonta a 18.450,00 €."), ("text", json.dumps({"IMPORTO": "18.450,00 €"}))]
    events, model, store = _turn(tmp_path, monkeypatch, claude, script, DOC)
    assert "il documento aperto" in json.dumps(model.requests[0], ensure_ascii=False)
    result, = claude.results
    assert "{RISPOSTA_1}" in result["text"] and "{IMPORTO}: trovato." in result["text"]
    assert "18.450" not in result["text"]
    kept = {"RISPOSTA_1": "Il credito ammonta a 18.450,00 €.", "IMPORTO": "18.450,00 €"}
    assert store.note("s1", NOTE_KEY) == kept
    values = {k: v for e in events if e["type"] == "variables" for k, v in e["values"].items()}
    reply = Reply(text="".join(e["text"] for e in events if e["type"] == "text"), variables=values)
    assert reply.answer == "Il credito è di 18.450,00 €." and reply.history_text == "Il credito è di {IMPORTO}."
    # The next turn: Claude reads the names it has, and a new answer takes the next number.
    claude = Claude([("leggi", {"compito": "Indica la data della diffida aperta in {DOCUMENTO}."})])
    _turn(tmp_path, monkeypatch, claude, [("text", "La diffida non è datata.")], DOC)
    assert "VARIABILI GIÀ AVUTE\n{RISPOSTA_1}, {IMPORTO}" in claude.turns[0]["prompt"]
    assert "{RISPOSTA_2}" in claude.results[0]["text"]
    assert store.note("s1", NOTE_KEY) == kept | {"RISPOSTA_2": "La diffida non è datata."}


@UNIX
def test_a_task_that_copies_the_lawyer_or_names_what_is_not_there_never_reaches_the_9b(tmp_path, monkeypatch):
    claude = Claude([("leggi", {"compito": PROMPT}), ("leggi", {"compito": "Riassumi {DOC_3}."}),
                     ("scrivi_documento", {"compito": WRITE, "valori": {"TOTALE": "il totale"}}),
                     ("leggi", {"compito": "Riassumi il documento.", "valori": {"RISPOSTA_9": "x"}}),
                     ("modifica_documento", {"compito": "Aggiungi la firma in fondo."}),
                     ("cancella_tutto", {})])
    events, model, _ = _turn(tmp_path, monkeypatch, claude)
    assert [r["error"] for r in claude.results] == [True] * 6
    texts = [r["text"] for r in claude.results]
    assert "ripete le parole dell'avvocato" in texts[0] and "{DOC_3}" in texts[1] and "solo con leggi" in texts[2]
    assert "RISPOSTA_9" in texts[3] and "Non c'è un documento aperto" in texts[4]
    assert texts[5] == "Strumento sconosciuto: cancella_tutto."
    assert not model.requests and not [e for e in events if e["type"] == "tool_call"]


@UNIX
def test_app_actions_reach_the_app_as_they_are_and_a_new_document_is_read_back(tmp_path, monkeypatch):
    def app(sim, name, args):
        if name == "nuovo_documento":
            sim.execute("create_document", {"title": "Senza titolo", "pages": [{"title": "Pagina 1",
                                                                                "blocks": [_para("Bozza.")]}]})
            return {"ok": True}
        return {"ok": True} if name in BY_NAME else sim.execute(name, args)

    claude = Claude([("mostra", {"area": "conversazioni", "visibile": False}), ("nuovo_documento", {}),
                     ("modifica_documento", {"compito": "Aggiungi in fondo il paragrafo «Distinti saluti.»."}),
                     ("esporta", {"formato": "docx"}), ("esporta", {"formato": "xlsx"}), ("esporta", {"formato": "pdf"})])
    insert = ("tools", [("insert_block", {"page": 1, "position": 2, "block": _para("Distinti saluti.")})])
    events, _, _ = _turn(tmp_path, monkeypatch, claude, [insert, ("text", "Fatto.")], export_formats=("docx",), app=app)
    calls = [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call"]
    assert calls[:3] == [("mostra", {"area": "conversazioni", "visibile": False}), ("nuovo_documento", {}),
                         ("read_document", {})]
    assert ("export_file", {"format": "docx"}) in calls and ("export_pdf", {}) in calls
    assert not any(name == "export_file" and args == {"format": "xlsx"} for name, args in calls)
    results = claude.results
    assert results[0] == {"text": "Fatto.", "error": False} and results[1] == {"text": "Fatto.", "error": False}
    assert not results[2]["text"].startswith("Non c'è un documento aperto")
    assert results[4] == {"text": "Questa versione dell'app non salva in formato xlsx.", "error": True}


@UNIX
@pytest.mark.parametrize("claude", [Claude(error="rate_limit"), None])
def test_without_claude_the_turn_is_a_service_error_and_the_9b_never_stands_in(tmp_path, monkeypatch, claude):
    events, model, _ = _turn(tmp_path, monkeypatch, claude)
    assert events == [{"type": "error", "message": SERVICE_ERROR}] and not model.requests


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
    assert [claimable(n) for n in ("TOTALE", "DATA_UDIENZA", "DOC_1", "DOCUMENTO", "RISPOSTA_2", "NOTA_1", "totale",
                                   "T")] == [True, True, False, False, False, False, False, False]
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
    (b'{"call":{"name":"leggi","input":{"compito":"x"}}}\n', ("call", {"name": "leggi", "input": {"compito": "x"}})),
    (b'{"reply":"Fatto."}\n', ("reply", "Fatto.")),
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
    """Claude as the worker's login shows it: each of `calls` through the worker's relay, then `answer`."""

    def __init__(self, calls=(), answer="Ho finito.", failure=None):
        self.calls, self.answer, self.failure = calls, answer, failure
        self.seen = []

    async def converse(self, prompt, tools, call, *, max_turns):
        self.seen.append((prompt, [t.name for t in tools], max_turns))
        if self.failure:
            raise self.failure
        for name, arguments in self.calls:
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

    login = FakeLogin([("leggi", {"compito": "Riassumi {DOC_1}."})], answer="Ecco il riassunto: {RISPOSTA_1}")
    request = json.dumps({"holder": "", "prompt": "MESSAGGIO DELL'AVVOCATO\nRiassumi."}).encode() + b"\n"
    result = json.dumps({"result": {"text": "Fatto. Risposta: {RISPOSTA_1}.", "error": False}}).encode() + b"\n"
    assert _worker(monkeypatch, capsys, request + result, login) == [
        {"call": {"name": "leggi", "input": {"compito": "Riassumi {DOC_1}."}}},
        {"reply": "Ecco il riassunto: {RISPOSTA_1}"}]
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
    login = FakeLogin([("leggi", {"compito": "Riassumi."})])
    assert _worker(monkeypatch, capsys, request, login) == [{"call": {"name": "leggi", "input": {"compito": "Riassumi."}}}]
    bad = json.dumps({"result": {"text": "x"}}).encode() + b"\n"
    assert len(_worker(monkeypatch, capsys, request + bad, FakeLogin([("leggi", {"compito": "Riassumi."})]))) == 1
