"""Claude's turn (rfc/113): the API's side of the conversation the planner worker holds with Claude.

The worker sends the turn to Claude and relays each tool Claude calls; this module carries the call out and answers.
A WORK tool is one task for the 9B: the local pipeline runs on Claude's instruction alone, with its variables
replaced by their values and no history, so the 9B never reads the lawyer's message (§1). Its writes reach the app as
they happen; its words become variables; Claude reads only an outcome composed from the facts of the run (§4). An
APP action is sent to the app as it is. Claude's last answer is the turn's reply, its variables shown by the app.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .. import protocol
from ..tools import MUTATING
from .catalog import BY_NAME, Kind, Task, Tool, brief
from .checks import writes
from .dispatch import Superseded
from .public_task import LINE_BYTES, PROMPT_BYTES, TURN_BUDGET
from .runstate import Outcome, Phase, Run, Session
from .scheduler import StructuredOutputError, pinging
from .variables import ANSWER, ATTACHMENT, DOCUMENT, NOTE, NOTE_KEY, Variables, claimable, resolved, unknown

if TYPE_CHECKING:
    from .runs import RunManager

SERVICE_ERROR = "Servizio temporaneamente indisponibile. Riprova tra poco."
COPIED_WORDS = 10  # this many words in a row from the lawyer's message make a task a copy of it (§7)
_WORD = re.compile(r"\w+")
_QUOTED = re.compile(r"«[^»]*»|\"[^\"]*\"|“[^”]*”")
DONE_OUTCOMES = frozenset({Outcome.DONE, Outcome.DONE_IDLE, Outcome.ANALYSIS})
WHY = {
    Outcome.PARTIAL: "il lavoro si è fermato prima della fine",
    Outcome.STUCK: "non è stato possibile portarlo a termine",
    Outcome.STEP_LIMIT: "il compito era troppo lungo: dividilo in compiti più piccoli",
    Outcome.CONTEXT_FULL: "il materiale è troppo ampio per un solo compito: restringilo",
    Outcome.MODEL_ERROR: "il servizio non ha risposto",
    Outcome.WEB_UNVERIFIED: "la ricerca sul web non ha dato riscontri verificabili",
    Outcome.ADMISSION: "il compito non è eseguibile così com'è scritto",
}
PROBE = "Prova tecnica del collegamento: rispondi soltanto «Pronto.», senza usare strumenti."
VALUES_PROMPT = ("Estrai dalla RISPOSTA i dati elencati, ciascuno esattamente come vi è scritto, senza calcoli né "
                 "aggiunte. Un dato che la RISPOSTA non contiene è null.")
log = logging.getLogger(__name__)


@dataclass
class Answer:
    """What Claude reads of a call: the outcome, and whether the call failed."""

    text: str
    error: bool = False


@dataclass
class Turn:
    """One turn's request and what changed in it: the open document as the app last gave it, stale once a task or an
    action may have changed it."""

    request: dict[str, Any]
    session: Session
    variables: Variables
    names: dict[int, str]
    document: dict[str, Any] | None
    stale: bool = False
    tools: list[str] = field(default_factory=list)

    @property
    def session_id(self) -> str:
        return self.request["sessionId"]

    def task_values(self) -> dict[str, str]:
        """What a task's variables are replaced with for the 9B: an attachment by its number and name, as the 9B's
        own material numbers it; the open document as such; every value found so far as it is."""
        material = {f"{ATTACHMENT}_{n}": f"doc. {n} «{name}»" for n, name in self.names.items()}
        return {**self.variables.values, **material, DOCUMENT: "il documento aperto"}


def copied(task: str, said: list[str]) -> bool:
    """Whether `task` repeats COPIED_WORDS words in a row of what the lawyer wrote: the text the lawyer dictates
    between quotes is theirs to have written as it is, and never counts."""
    runs = set()
    for text in said:
        words = [w.casefold() for w in _WORD.findall(_QUOTED.sub(" | ", text))]
        runs.update(tuple(words[i:i + COPIED_WORDS]) for i in range(len(words) - COPIED_WORDS + 1))
    words = [w.casefold() for w in _WORD.findall(task)]
    return any(tuple(words[i:i + COPIED_WORDS]) in runs for i in range(len(words) - COPIED_WORDS + 1))


def kept_history(history: list[dict[str, str]], prompt: str) -> list[dict[str, str]]:
    """The newest turns whose brief fits PROMPT_BYTES, the message and the material taking what they need first."""
    room = PROMPT_BYTES - len(prompt.encode()) - (64 << 10)
    kept: list[dict[str, str]] = []
    for turn in reversed(history):
        room -= len(turn["text"].encode()) + 16
        if room < 0:
            break
        kept.append(turn)
    return kept[::-1]


def outcome(run: Run | None, produced: list[str], document: dict[str, Any] | None) -> Answer:
    """The outcome Claude reads of one task, composed from the run's facts and never from its text (§4)."""
    if run is None:
        return Answer("Non completato: il servizio non ha risposto.", error=True)
    ended = run.state.outcome
    if ended in DONE_OUTCOMES:
        lines = ["Fatto."]
    else:
        why = WHY.get(ended, WHY[Outcome.STUCK])
        if run.state.clarification_requested:
            why = "manca un dato che solo l'avvocato conosce; la domanda è nella scheda qui sotto"
        lines = [("Fatto in parte: " if writes(run.state.calls) else "Non completato: ") + why + "."]
    if any(c.ok and c.name == "create_document" for c in run.state.calls):
        pages = len((document or {}).get("pages") or [])
        lines.append(f"Documento creato e aperto nell'editor: {pages} pagin{'a' if pages == 1 else 'e'}.")
    elif done := writes(run.state.calls):
        pages = sorted({p for c in done if isinstance(p := c.args.get("page"), int)})
        where = f", pagin{'a' if len(pages) == 1 else 'e'} {', '.join(map(str, pages))}" if pages else ""
        lines.append(f"Modifiche applicate al documento: {len(done)}{where}.")
    lines.extend(produced)
    return Answer(" ".join(lines), error=ended not in DONE_OUTCOMES)


class Conductor:
    def __init__(self, runs: RunManager) -> None:
        self.runs = runs

    async def turn(self, request: dict[str, Any], holder: str) -> AsyncIterator[dict[str, Any]]:
        """The turn's events for the app: the 9B's work and the app's actions as they happen, the values found, then
        Claude's reply and done; a service error when Claude cannot be reached, which the 9B never stands in for."""
        store, session_id = self.runs.store, request["sessionId"]
        cards = await asyncio.to_thread(store.cards, session_id) if store.available else []
        kept = await asyncio.to_thread(store.note, session_id, NOTE_KEY) if store.available else None
        document = request.get("document") if isinstance(request.get("document"), dict) else None
        session = self.runs.open_session(session_id)
        turn = Turn(request, session, Variables.loaded(kept), {c["index"]: c["name"] for c in cards}, document)
        # The material by its names, for the app to show where Claude writes them.
        for number, name in turn.names.items():
            turn.variables.put(f"{ATTACHMENT}_{number}", name)
        if document is not None:
            turn.variables.put(DOCUMENT, str((document.get("metadata") or {}).get("title") or "il documento aperto"))
        history = kept_history([{"role": t["role"], "text": t["text"]} for t in request.get("history") or []
                                if not t.get("card")], request["prompt"])
        said = brief(request["prompt"], history, cards, document, turn.variables.kept())
        started, ended = time.monotonic(), "error"
        try:
            async with asyncio.timeout(TURN_BUDGET):
                async for event in self._converse(turn, holder, said):
                    if event.get("type") == "done":
                        ended = "done"
                    yield event
        except TimeoutError:
            ended = "timeout"
            yield protocol.error(SERVICE_ERROR)
        except Superseded:
            ended = "superseded"
        except (OSError, ValueError) as error:
            ended = type(error).__name__
            yield protocol.error(SERVICE_ERROR)
        finally:
            self.runs.close_session(session_id, session)
            log.info("turn %s ended=%s tools=%s elapsed_s=%.1f", session.run_id, ended, ",".join(turn.tools),
                     time.monotonic() - started)

    async def _converse(self, turn: Turn, holder: str, said: str) -> AsyncIterator[dict[str, Any]]:
        if fresh := dict(turn.variables.fresh):
            turn.variables.fresh.clear()
            yield protocol.variables(fresh)
        reader, writer = await asyncio.open_unix_connection(self.runs.settings.planner_socket, limit=LINE_BYTES)
        try:
            message: dict[str, Any] = {"holder": holder, "prompt": said}
            if (selection := turn.request.get("plannerSelection")) is not None:
                message["selection"] = selection
            writer.write(_line(message))
            await writer.drain()
            while True:
                waiting = asyncio.create_task(reader.readline())
                try:
                    async for beat in pinging(waiting):
                        yield beat
                    line = await waiting
                finally:
                    waiting.cancel()
                kind, body = _message(line)
                if kind == "call":
                    answer = Answer("")
                    async for event in self.call(turn, body["name"], body["input"], answer):
                        yield event
                    if self.runs.superseded(turn.session_id, turn.session):
                        return
                    writer.write(_line({"result": {"text": answer.text, "error": answer.error}}))
                    await writer.drain()
                    continue
                if kind == "reply":
                    if fresh := dict(turn.variables.fresh):
                        turn.variables.fresh.clear()
                        yield protocol.variables(fresh)
                    yield protocol.text(body)
                    yield protocol.DONE
                    return
                log.warning("planner worker ended the turn: %s", body)
                yield protocol.error(SERVICE_ERROR)
                return
        finally:
            writer.close()
            await asyncio.gather(writer.wait_closed(), return_exceptions=True)

    async def call(self, turn: Turn, name: str, args: dict[str, Any], answer: Answer) -> AsyncIterator[dict[str, Any]]:
        """One tool Claude called, carried out: its events for the app; what Claude reads of it into `answer`."""
        tool = BY_NAME.get(name)
        turn.tools.append(name if tool else "?")
        if tool is None or not isinstance(args, dict):
            answer.text, answer.error = f"Strumento sconosciuto: {name}.", True
            return
        events = self._work(turn, tool, args, answer) if tool.kind is Kind.WORK else self._app(turn, tool, args, answer)
        async for event in events:
            yield event
        if fresh := dict(turn.variables.fresh):
            turn.variables.fresh.clear()
            if self.runs.store.available:
                await asyncio.to_thread(self.runs.store.save_note, turn.session_id, NOTE_KEY, turn.variables.kept(),
                                        create=True)
            yield protocol.variables(fresh)

    async def _work(self, turn: Turn, tool: Tool, args: dict[str, Any], answer: Answer
                    ) -> AsyncIterator[dict[str, Any]]:
        task = str(args.get("compito") or "").strip()
        asked = args.get("valori") or {}
        said = [turn.request["prompt"], *(t["text"] for t in turn.request.get("history") or [] if t["role"] == "user")]
        values = turn.task_values()
        refusal = ""
        if copied(task, said):
            refusal = ("Il compito ripete le parole dell'avvocato: riscrivilo con parole tue, come istruzione precisa. "
                       "Il testo che l'avvocato detta tra virgolette puoi riportarlo tra virgolette.")
        elif missing := unknown(task, values):
            refusal = "Queste variabili non esistono: " + ", ".join(f"{{{n}}}" for n in missing) + "."
        elif not isinstance(asked, dict) or tool.task is not Task.READ and asked:
            refusal = "`valori` va solo con leggi, come oggetto NOME → che dato è."
        elif bad := [n for n in asked if not claimable(n) or not isinstance(asked[n], str)]:
            refusal = ("Nomi non validi in `valori`: " + ", ".join(bad) + ". Usa MAIUSCOLE, cifre e _, non DOC_, "
                       "DOCUMENTO, RISPOSTA_ o NOTA_.")
        if refusal:
            answer.text, answer.error = refusal, True
            return
        if turn.stale:
            async for event in self._readback(turn):
                yield event
        if tool.task is Task.EDIT and turn.document is None:
            answer.text, answer.error = ("Non c'è un documento aperto da modificare: scrivine uno nuovo o chiedi "
                                         "all'avvocato di aprirlo."), True
            return
        request = {**turn.request, "prompt": resolved(task, values), "history": [], "attachments": [],
                   "document": turn.document, "_task": tool.task}
        preparing = asyncio.create_task(self.runs.prepare(request))
        try:
            async for beat in pinging(preparing):
                yield beat
            plan = await preparing
        finally:
            preparing.cancel()
        words: list[str] = []
        run: Run | None = None
        async with aclosing(self.runs.perform(plan, turn.session)) as events:
            async for event in events:
                if isinstance(event, Run):
                    run = event
                elif event["type"] == "text":
                    words.append(event["text"])
                elif event["type"] == "error":
                    words.append(event["message"])
                elif event["type"] != "done":
                    yield event
        if run is None or run.state.outcome is Outcome.SUPERSEDED:
            return
        if any(c.name in MUTATING for c in run.state.calls):
            async for event in self._readback(turn):
                yield event
        text = "".join(words).strip()
        produced = []
        if text:
            prefix = ANSWER if tool.task is Task.READ and run.state.outcome in DONE_OUTCOMES else NOTE
            produced.append(f"{'Risposta' if prefix == ANSWER else 'Note'}: {{{turn.variables.numbered(prefix, text)}}}.")
        if asked and text and run.state.outcome in DONE_OUTCOMES:
            found: dict[str, str | None] = {}
            async for event in self._values(run, text, asked, found):
                yield event
            for name in asked:
                if found.get(name):
                    turn.variables.put(name, found[name])
                    produced.append(f"{{{name}}}: trovato.")
                else:
                    produced.append(f"{{{name}}}: non trovato.")
        result = outcome(run, produced, turn.document)
        answer.text, answer.error = result.text, result.error

    async def _values(self, run: Run, text: str, asked: dict[str, str], found: dict[str, str | None]
                      ) -> AsyncIterator[dict[str, Any]]:
        """The values Claude named, as the 9B's own answer writes them (§2): null for one it does not hold."""
        schema = {"type": "object", "additionalProperties": False, "required": list(asked),
                  "properties": {name: {"anyOf": [{"type": "string", "maxLength": 300}, {"type": "null"}]}
                                 for name in asked}}
        wanted = "\n".join(f"{name}: {what}" for name, what in asked.items())
        messages = [{"role": "system", "content": VALUES_PROMPT},
                    {"role": "user", "content": f"RISPOSTA:\n{text}\n\nDATI:\n{wanted}"}]
        try:
            async for event in self.runs.scheduler.structured(messages, schema, 128 + 96 * len(asked), run.metrics,
                                                              phase=Phase.VALUES, key=run.plan.session_id):
                if event.get("type") == "json":
                    data = event["data"] if isinstance(event["data"], dict) else {}
                    found.update({n: v.strip() for n, v in data.items() if n in asked and isinstance(v, str) and v.strip()})
                else:
                    yield event
        except (StructuredOutputError, OSError):
            log.warning("values not extracted")

    async def _readback(self, turn: Turn) -> AsyncIterator[dict[str, Any]]:
        """The open document as the app holds it now, for the next task."""
        result: dict[str, Any] = {}
        async for event in self.runs.dispatcher.send(turn.session, "read_document", {}, result):
            yield event
        data = result.get("data")
        turn.document = data if result.get("ok") and isinstance(data, dict) else None
        turn.stale = False

    async def _app(self, turn: Turn, tool: Tool, args: dict[str, Any], answer: Answer
                   ) -> AsyncIterator[dict[str, Any]]:
        name, wire = tool.name, args
        if name == "esporta":
            form = args.get("formato")
            if form != "pdf" and form not in set(turn.request.get("exportFormats") or ()):
                answer.text, answer.error = f"Questa versione dell'app non salva in formato {form}.", True
                return
            name, wire = ("export_pdf", {}) if form == "pdf" else ("export_file", {"format": form})
        result: dict[str, Any] = {}
        async for event in self.runs.dispatcher.send(turn.session, name, wire, result):
            yield event
        if tool.name == "nuovo_documento" and result.get("ok"):
            turn.stale = True
        answer.text, answer.error = ("Fatto.", False) if result.get("ok") else ("Non riuscito: l'app non l'ha "
                                                                                 "confermato.", True)


async def probe(socket: str) -> None:
    """One synthetic turn through the planner worker, each call answered as unavailable: raises unless Claude
    replies (deploy/personal-planner.sh, before the switch)."""
    reader, writer = await asyncio.open_unix_connection(socket, limit=LINE_BYTES)
    try:
        writer.write(_line({"holder": "", "prompt": PROBE}))
        await writer.drain()
        async with asyncio.timeout(TURN_BUDGET):
            while (said := _message(await reader.readline()))[0] == "call":
                writer.write(_line({"result": {"text": "Non disponibile in questa prova.", "error": True}}))
                await writer.drain()
    finally:
        writer.close()
    if said[0] != "reply":
        raise RuntimeError(f"planner worker: {said[1]}")


def _line(message: dict[str, Any]) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode() + b"\n"


def _message(line: bytes) -> tuple[str, Any]:
    """One line from the worker: ("call", {name, input}), ("reply", text) or ("error", reason)."""
    try:
        data = json.loads(line)
    except ValueError:
        return "error", "unreadable"
    if not isinstance(data, dict) or len(data) != 1:
        return "error", "unreadable"
    (kind, body), = data.items()
    if kind == "call" and isinstance(body, dict) and isinstance(body.get("name"), str) and isinstance(
            body.get("input"), dict):
        return "call", body
    if kind == "reply" and isinstance(body, str):
        return "reply", body
    return "error", body if kind == "error" and isinstance(body, str) else "unreadable"
