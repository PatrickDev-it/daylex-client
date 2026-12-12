"""Claude's turn (rfc/113): the API's side of the conversation the planner worker holds with Claude.

The worker sends the turn to Claude and relays each tool Claude calls; this module carries the call out and answers.
Claude's plan comes first: what it understood is its first words to the lawyer, and its steps a to-do list the app
ticks off as the calls go. A WORK tool is one task for the 9B: the local pipeline runs on Claude's instruction alone,
with its variables replaced by their values and no history, so the 9B never reads the lawyer's message (§1). Its
writes reach the app as they happen; its words become variables; Claude reads only an outcome composed from the facts
of the run (§4). Readings that do not depend on each other come in one call and run at the same time, each a task
with a run of its own (rfc/115 §4). An APP action is sent to the app as it is. Claude's words reach the app as Claude
writes them (rfc/114), its variables shown by the app.

Nothing the tools read reaches Claude the other way either: the history it reads keeps the lawyer's words without the
line of file names the app appends, and of the assistant's only the paragraphs Claude itself wrote (SAID_KEY).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from .. import protocol
from ..protocol import ATTACHMENTS_MARKER, PlanState
from ..tools import MUTATING
from . import support
from .catalog import BY_NAME, MAX_STEPS, MAX_TOGETHER, STEP, TASKS, Aim, Kind, Tool, brief
from .checks import writes
from .dispatch import Superseded
from .public_task import LINE_BYTES, PROMPT_BYTES, TURN_BUDGET
from .recipes import Brief, Task
from .runstate import Outcome, Phase, Run, RunState, Session, place
from .scheduler import StructuredOutputError, merged, pinging
from .variables import (
    ANSWER,
    ATTACHMENT,
    CHECK,
    DOCUMENT,
    NOTE,
    NOTE_KEY,
    QUESTION,
    Variables,
    unclaimable,
    unknown,
)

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
# Each value a string, empty for one the answer does not hold. Asked «esattamente come vi è scritto» with null for a
# missing one, the 9B gave null for a total its own answer stated one time in eight, and Claude told the lawyer the
# invoice was not there; it also wrote the word «null» as a value. These words and a string gave every stated value
# and no other, 8 times of 8 on three answers (task_bench domanda_importo, rfc/115).
VALUES_PROMPT = ("Estrai dalla RISPOSTA i dati elencati. Per ciascuno copia le parole della RISPOSTA che lo esprimono, "
                 "come sono scritte, senza calcoli né aggiunte: una cifra con la sua unità, una data, un nome, il nome "
                 "di un documento, sì o no. È una stringa vuota solo un dato di cui la RISPOSTA non dice nulla.")
NO_VALUE = frozenset({"", "null", "none"})
SAID_KEY = "said"  # the case file's note: the fingerprints of the paragraphs Claude wrote in this conversation
SAID_LIMIT = 4000  # the newest ones kept
UNSEEN = "[testo non disponibile]"  # in Claude's history, in place of assistant text it did not write
QUESTION_CHARS = 600  # a closing paragraph longer than this is the answer, not a question
_PARAGRAPH = re.compile(r"\n\s*\n")
# A closing question that offers more work («Vuoi che prepari anche…?») rather than asking for what is missing.
_OFFER = re.compile(r"(?i)^\W*(?:se\s+)?(?:vuoi|vuole|volete|desideri|desidera|preferisci|preferisce|posso|possiamo|"
                    r"serve\s+altro|hai\s+bisogno|ha\s+bisogno|fammi\s+sapere|mi\s+faccia\s+sapere)\b")
log = logging.getLogger(__name__)


@dataclass
class Answer:
    """What Claude reads of a call: the outcome, and whether the call failed."""

    text: str
    error: bool = False


@dataclass
class Turn:
    """One turn's request and what changed in it: the open document as the app last gave it, stale once a task or an
    action may have changed it; what Claude has said in this conversation; its plan once it has shown one."""

    request: dict[str, Any]
    session: Session
    variables: Variables
    names: dict[int, str]
    document: dict[str, Any] | None
    said: list[str] = field(default_factory=list)
    stale: bool = False
    tools: list[str] = field(default_factory=list)
    aim: Aim | None = None
    todo: list[dict[str, str]] = field(default_factory=list)

    @property
    def session_id(self) -> str:
        return self.request["sessionId"]

    def task_values(self) -> dict[str, str]:
        """What a task's variables are replaced with for the 9B: an attachment by its number and name, as the 9B's
        own material numbers it; the open document as such; every value found so far as it is."""
        material = {f"{ATTACHMENT}_{n}": f"doc. {n} «{name}»" for n, name in self.names.items()}
        return {**self.variables.values, **material, DOCUMENT: "il documento aperto"}

    def step(self, number: Any, tool: Tool, taken: frozenset[int] = frozenset()) -> int | None:
        """The index of the step of the plan a call works on: the one it names; for a task that names none, the
        first not done yet, nor `taken` by a task of the same call; None without a plan."""
        if isinstance(number, int) and 1 <= number <= len(self.todo):
            return number - 1
        if tool.kind is Kind.WORK:
            return next((i for i, item in enumerate(self.todo) if item["state"] != PlanState.DONE and i not in taken),
                        None)
        return None


@dataclass
class Job:
    """One task of a call for the 9B: Claude's brief, the values it asks for apart, the step of the plan it works on;
    then its run and what the run said, before any of it has a name for Claude."""

    work: Brief
    asked: dict[str, str]
    step: int | None
    run: Run | None = None
    text: str = ""
    question: str = ""
    looped: bool = False
    found: dict[str, str | None] | None = None  # the values asked for, once the answer has been searched for them
    failed: bool = False


def fingerprint(paragraph: str) -> str:
    return hashlib.sha256(" ".join(paragraph.split()).encode()).hexdigest()[:24]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in _PARAGRAPH.split(text) if p.strip()]


def seen(history: list[dict[str, str]], said: set[str]) -> list[dict[str, str]]:
    """The history as Claude may read it (rules 2 to 4 of AGENTS.md): the lawyer's words as written, without the line
    of file names the app appends; of the assistant's, only the paragraphs Claude wrote, and in place of any other
    run of them (an earlier 9B reply, the app's own notes) one UNSEEN."""
    out = []
    for turn in history:
        if turn["role"] == "user":
            out.append({"role": "user", "text": turn["text"].split(ATTACHMENTS_MARKER)[0]})
            continue
        kept: list[str] = []
        for paragraph in paragraphs(turn["text"]):
            shown = paragraph if fingerprint(paragraph) in said else UNSEEN
            if shown != UNSEEN or not kept or kept[-1] != UNSEEN:
                kept.append(shown)
        if kept:
            out.append({"role": "assistant", "text": "\n\n".join(kept)})
    return out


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


def asks(text: str) -> tuple[str, str]:
    """The 9B's words apart from the question to the lawyer they close with: a last paragraph that asks («?») for
    what is missing. A closing offer to do more is dropped: the lawyer hears one voice, and offers are Claude's."""
    parts = paragraphs(text)
    if parts and parts[-1].endswith("?") and len(parts[-1]) <= QUESTION_CHARS:
        last = parts.pop()
        return "\n\n".join(parts), "" if _OFFER.match(last) else last
    return "\n\n".join(parts), ""


_FENCED = re.compile(r"\A```(?:json)?\s*\n(.*)\n```\Z", re.DOTALL)


def sections(text: str) -> str:
    """A reply the 9B wrote as one JSON object of its parts, as those parts under their titles: asked for «tre parti
    (domande, motivi, punti deboli)», it answered «{"domande": "1. …", "motivi": "…"}», and the lawyer read the
    braces (task_bench analisi_citazione, rfc/115). A single part is the reply itself, its key no title. Any other text
    as it is."""
    body = text.strip()
    body = m[1].strip() if (m := _FENCED.match(body)) else body
    if not (body.startswith("{") and body.endswith("}")):
        return text
    try:
        parts = json.loads(body)
    except ValueError:
        return text
    if not parts or not all(isinstance(v, str) or (isinstance(v, list) and all(isinstance(i, str) for i in v))
                            for v in parts.values()):
        return text
    written = {title: part if isinstance(part, str) else "\n".join(f"- {item}" for item in part)
               for title, part in parts.items()}
    if len(written) == 1:
        return next(iter(written.values()))
    return "\n\n".join(f"### {title.replace('_', ' ').capitalize()}\n{part}" for title, part in written.items())


def checked(state: RunState, name: str) -> str:
    """What Claude reads of the server's checks of a task's work (pipeline.critique_report): how many points are
    still open, never which: those are in `name`, for the app to show or a next task to read."""
    counts = []
    if state.checklist:
        left = sum(point["status"] != "fixed" for point in state.checklist)
        counts.append(f"punti della critica ancora aperti: {left} su {len(state.checklist)}")
    if bad := sum(len(support.problems(found)) + len(clashes) + len(loose) for _, found, clashes, loose in state.support):
        counts.append(f"attribuzioni ai precedenti da rivedere: {bad}")
    return f"Controllo del lavoro: {{{name}}}" + (f" ({'; '.join(counts)})" if counts else "") + "."


LOOPED = ("il modello si è ripetuto senza concludere e la sua risposta è stata scartata: rifai il compito più "
          "stretto, con una sola domanda")


def outcome(run: Run | None, produced: list[str], document: dict[str, Any] | None, looped: bool = False) -> Answer:
    """The outcome Claude reads of one task, composed from the run's facts and never from its text (§4)."""
    if run is None:
        return Answer("Non completato: il servizio non ha risposto.", error=True)
    ended = run.state.outcome
    if ended in DONE_OUTCOMES:
        lines = ["Fatto."]
    else:
        why = LOOPED if looped else WHY.get(ended, WHY[Outcome.STUCK])
        if run.state.clarification_requested:
            why = "manca un dato che solo l'avvocato conosce; la domanda è nella scheda che l'avvocato vede"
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


def named(turn: Turn, tool: Tool, job: Job, run: Run) -> Answer:
    """What Claude reads of one task that ran: its outcome, and under the name of a variable each its words, its
    question, the server's checks of its work and the values asked of it."""
    produced = []
    if job.text and tool.task is Task.READ:
        prefix = ANSWER if run.state.outcome in DONE_OUTCOMES else NOTE
        produced.append(f"{'Risposta' if prefix == ANSWER else 'Note'}: {{{turn.variables.numbered(prefix, job.text)}}}.")
    if job.question:
        produced.append(f"Domanda per l'avvocato: {{{turn.variables.numbered(QUESTION, job.question)}}}: mostragliela "
                        "com'è e aspetta la sua risposta prima di andare avanti su questo punto.")
    if run.state.reports:
        produced.append(checked(run.state, turn.variables.numbered(CHECK, "\n\n".join(
            r.strip() for r in run.state.reports))))
    for name in job.asked if job.found is not None else ():
        if value := job.found.get(name):
            turn.variables.put(name, value)
            produced.append(f"{{{name}}}: trovato.")
        else:
            produced.append(f"{{{name}}}: la risposta non lo riporta.")
    return outcome(run, produced, turn.document, job.looped)


def refused(turn: Turn, tool: Tool) -> str:
    """Why a call cannot go on at this point of the turn, or "": a task before the plan, a change in a plan that only
    answers."""
    if turn.aim is None and tool.kind is Kind.WORK:
        return "Prima chiama piano: l'avvocato deve vedere subito che cosa hai capito e che cosa farai."
    if turn.aim is Aim.ANSWER and tool.changes:
        return ("Il tuo piano è una risposta: l'avvocato vuole sapere, non cambiare. Non scrivere, non modificare e non "
                "salvare nulla; se invece chiede un lavoro, richiama piano con tipo «lavoro».")
    return ""


def admitted(turn: Turn, task: Task, args: dict[str, Any]) -> Brief | str:
    """A task as Claude made it (recipes.Brief), or why it cannot reach the 9B: a field out of shape, the lawyer's
    words copied, a variable that does not exist, values asked of a task that does not read."""
    work = Brief.of(task, args)
    if isinstance(work, str):
        return work
    asked = args.get("valori") or {}
    said = [turn.request["prompt"], *(t["text"] for t in turn.request.get("history") or [] if t["role"] == "user")]
    if copied(work.words(), said):
        return ("Il compito ripete le parole dell'avvocato: riscrivilo con parole tue, come istruzione precisa. "
                "Il testo che l'avvocato detta tra virgolette puoi riportarlo tra virgolette.")
    if missing := unknown(" ".join((work.words(), *work.material)), turn.task_values()):
        return "Queste variabili non esistono: " + ", ".join(f"{{{n}}}" for n in missing) + "."
    if not isinstance(asked, dict) or task is not Task.READ and asked:
        return "`valori` va solo con leggi, come oggetto NOME → che dato è."
    if any(not isinstance(what, str) for what in asked.values()):
        return "In `valori` ogni nome vuole una frase che dice che dato è."
    if faults := {name: why for name in asked if (why := unclaimable(name))}:
        # Why first, in the server's words, which the log keeps; then Claude's names, which it does not.
        return f"Nomi non validi in `valori` ({'; '.join(dict.fromkeys(faults.values()))}): {', '.join(faults)}."
    return work


def jobs(turn: Turn, tool: Tool, args: dict[str, Any]) -> list[Job] | str:
    """The tasks of one call, each admitted and on its step of the plan, or why the call cannot go on: one task, or
    for a tool that runs several together (Tool.together) those of TASKS, none asking for a value another asks for."""
    items = args.get(TASKS) if tool.together else [args]
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items) or tool.together and not (
            2 <= len(items) <= MAX_TOGETHER):
        return f"`{TASKS}` vuole da 2 a {MAX_TOGETHER} compiti, ognuno con la sua ricetta e il suo obiettivo."
    made: list[Job] = []
    for number, item in enumerate(items, 1):
        work = admitted(turn, tool.task, item)
        if isinstance(work, str):
            return f"Compito {number}: {work}" if tool.together else work
        asked = item.get("valori") or {}
        if twice := sorted(set(asked) & {name for job in made for name in job.asked}):
            return f"Compito {number}: `valori` chiede un nome che un altro compito chiede già: {', '.join(twice)}."
        step = turn.step(item.get(STEP), tool, frozenset(job.step for job in made if job.step is not None))
        made.append(Job(work, asked, step))
    return made


class Conductor:
    def __init__(self, runs: RunManager) -> None:
        self.runs = runs

    async def turn(self, request: dict[str, Any], holder: str) -> AsyncIterator[dict[str, Any]]:
        """The turn's events for the app: the 9B's work and the app's actions as they happen, the values found, then
        Claude's reply and done; a service error when Claude cannot be reached, which the 9B never stands in for."""
        store, session_id = self.runs.store, request["sessionId"]
        cards, kept, said = [], None, None
        if store.available:
            cards = await asyncio.to_thread(store.cards, session_id)
            kept = await asyncio.to_thread(store.note, session_id, NOTE_KEY)
            said = await asyncio.to_thread(store.note, session_id, SAID_KEY)
        document = request.get("document") if isinstance(request.get("document"), dict) else None
        session = self.runs.open_session(session_id)
        turn = Turn(request, session, Variables.loaded(kept), {c["index"]: c["name"] for c in cards}, document,
                    [f for f in said if isinstance(f, str)] if isinstance(said, list) else [])
        # The material by its names, for the app to show where Claude writes them.
        for number, name in turn.names.items():
            turn.variables.put(f"{ATTACHMENT}_{number}", name)
        if document is not None:
            turn.variables.put(DOCUMENT, str((document.get("metadata") or {}).get("title") or "il documento aperto"))
        history = seen([{"role": t["role"], "text": t["text"]} for t in request.get("history") or []
                        if not t.get("card")], set(turn.said))
        said_now = brief(request["prompt"], kept_history(history, request["prompt"]), cards, document,
                         turn.variables.kept())
        started, ended = time.monotonic(), "error"
        try:
            async with asyncio.timeout(TURN_BUDGET):
                async for event in self._converse(turn, holder, said_now):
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
            shown, writing = "", ""  # Claude's text of the turn the app has, and of it what Claude is still writing
            while True:
                waiting = asyncio.create_task(reader.readline())
                try:
                    async for beat in pinging(waiting):
                        yield beat
                    line = await waiting
                finally:
                    waiting.cancel()
                kind, body = _message(line)
                if kind == "text":
                    if not writing and (fresh := dict(turn.variables.fresh)):
                        turn.variables.fresh.clear()
                        yield protocol.variables(fresh)
                    writing += body
                    yield protocol.text(body)
                    continue
                if writing:
                    # A call or the end closes what Claude was writing: recorded as Claude's, and apart from what
                    # comes next even where the app's message runs on.
                    await self._record(turn, writing)
                    shown, writing = shown + writing, ""
                    if kind != "reply" and not shown.endswith("\n\n"):
                        shown += "\n\n"
                        yield protocol.text("\n\n")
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
                    # Streamed already, the reply is not said twice; a worker that does not stream says it here.
                    if " ".join(body.split()) not in " ".join(shown.split()):
                        if shown and not shown.endswith("\n\n"):
                            yield protocol.text("\n\n")
                        yield await self._say(turn, body)
                    yield protocol.DONE
                    return
                log.warning("planner worker ended the turn: %s", body)
                yield protocol.error(SERVICE_ERROR)
                return
        finally:
            writer.close()
            await asyncio.gather(writer.wait_closed(), return_exceptions=True)

    async def _say(self, turn: Turn, text: str) -> dict[str, Any]:
        """`text` of Claude's for the app, recorded first as Claude's."""
        await self._record(turn, text)
        return protocol.text(text)

    async def _record(self, turn: Turn, text: str) -> None:
        """`text` recorded as Claude's: the history of the next turns keeps it. Text streamed to the app is recorded
        once its piece of the turn is over; one recorded too late is only UNSEEN in the history."""
        if new := [f for p in paragraphs(text) if (f := fingerprint(p)) not in turn.said]:
            turn.said = [*turn.said, *new][-SAID_LIMIT:]
            if self.runs.store.available:
                await asyncio.to_thread(self.runs.store.save_note, turn.session_id, SAID_KEY, turn.said, create=True)

    async def call(self, turn: Turn, name: str, args: dict[str, Any], answer: Answer) -> AsyncIterator[dict[str, Any]]:
        """One tool Claude called, carried out: its events for the app; what Claude reads of it into `answer`."""
        tool = BY_NAME.get(name)
        turn.tools.append(name if tool else "?")
        if tool is None or not isinstance(args, dict):
            answer.text, answer.error = f"Strumento sconosciuto: {name}.", True
            return
        if tool.kind is Kind.PLAN:
            async for event in self._plan(turn, args, answer):
                yield event
            return
        made = None if (refusal := refused(turn, tool)) or tool.task is None else jobs(turn, tool, args)
        if isinstance(made, str):
            refusal = made
        if refusal:
            # Claude's call back to it unmade costs the turn a round trip: why, in the server's words before the items
            # of Claude's that a refusal may quote.
            log.info("turn %s refused %s: %s", turn.session.run_id, name, refusal.split(":", 1)[0])
            answer.text, answer.error = refusal, True
            return
        steps = [job.step for job in made] if made else [turn.step(args.get(STEP), tool)]
        args = {k: v for k, v in args.items() if k != STEP}
        if shown := any(step is not None for step in steps):
            for step in steps:
                if step is not None:
                    turn.todo[step]["state"] = PlanState.RUNNING
            yield protocol.plan(turn.todo)
        events = self._work(turn, tool, made, answer) if made else self._app(turn, tool, args, answer)
        async for event in events:
            yield event
        if shown and answer.text:  # no text: superseded, the turn is over
            for step, failed in zip(steps, [job.failed for job in made] if made else [answer.error], strict=True):
                # A step two tasks worked on is done when both are.
                if step is not None and turn.todo[step]["state"] != PlanState.FAILED:
                    turn.todo[step]["state"] = PlanState.FAILED if failed else PlanState.DONE
            yield protocol.plan(turn.todo)
        if fresh := dict(turn.variables.fresh):
            turn.variables.fresh.clear()
            if self.runs.store.available:
                await asyncio.to_thread(self.runs.store.save_note, turn.session_id, NOTE_KEY, turn.variables.kept(),
                                        create=True)
            yield protocol.variables(fresh)

    async def _plan(self, turn: Turn, args: dict[str, Any], answer: Answer) -> AsyncIterator[dict[str, Any]]:
        """Claude's plan, shown to the lawyer: what it understood, as its first words of the turn and once; its steps,
        as the to-do list the calls tick off. A plan made again keeps the steps already done."""
        understood = str(args.get("capito") or "").strip()
        steps = [s.strip() for s in args.get("passi") or [] if isinstance(s, str) and s.strip()][:MAX_STEPS]
        aim = args.get("tipo")
        if not understood or not steps or aim not in set(Aim):
            answer.text, answer.error = "piano vuole `capito`, `tipo` (risposta o lavoro) e almeno un passo.", True
            return
        if missing := unknown(" ".join([understood, *steps]), turn.variables.values):
            answer.text, answer.error = "Queste variabili non esistono: " + ", ".join(f"{{{n}}}" for n in missing) + ".", True
            return
        first = turn.aim is None
        done = {item["text"] for item in turn.todo if item["state"] == PlanState.DONE}
        turn.aim = Aim(aim)
        turn.todo = [{"text": s, "state": PlanState.DONE if s in done else PlanState.PENDING} for s in steps]
        if first:
            yield await self._say(turn, understood + "\n\n")
        yield protocol.plan(turn.todo)
        answer.text = ("L'avvocato vede che cosa hai capito e i passi." if first else "Passi aggiornati.") + (
            " Solo leggi e rispondi in chat." if turn.aim is Aim.ANSWER else "") + " Indica `passo` in ogni chiamata."

    async def _work(self, turn: Turn, tool: Tool, made: list[Job], answer: Answer) -> AsyncIterator[dict[str, Any]]:
        """The tasks of one call, run at the same time when they are several (rfc/115 §4), then named for Claude in
        the order it wrote them: whichever ends first, the same call numbers its answers the same way."""
        if turn.stale:
            async for event in self._readback(turn):
                yield event
        if tool.task is Task.EDIT and turn.document is None:
            answer.text, answer.error = ("Non c'è un documento aperto da modificare: scrivine uno nuovo o chiedi "
                                         "all'avvocato di aprirlo."), True
            made[0].failed = True
            return
        lanes = [str(lane) if lane else "" for lane in range(len(made))]
        tasks = merged([self._task(turn, job, lane) for job, lane in zip(made, lanes, strict=True)])
        async with self.runs.scheduler.row([place(turn.session_id, lane) for lane in lanes]), aclosing(tasks) as events:
            async for event in events:
                yield event
        ran = [(job, job.run) for job in made if job.run and job.run.state.outcome is not Outcome.SUPERSEDED]
        if len(ran) < len(made):
            return
        if any(c.name in MUTATING for _, run in ran for c in run.state.calls):
            async for event in self._readback(turn):
                yield event
        results = [named(turn, tool, job, run) for job, run in ran]
        for job, result in zip(made, results, strict=True):
            job.failed = result.error
        answer.text = "\n".join(result.text if len(made) == 1 else f"Compito {number}: {result.text}"
                                for number, result in enumerate(results, 1))
        answer.error = all(result.error for result in results)

    async def _task(self, turn: Turn, job: Job, lane: str) -> AsyncIterator[dict[str, Any]]:
        """One task's run, its events for the app; into `job` the run, what it said and the values asked of it. Beside
        the first task of a call, each in a lane of its own (runstate.place)."""
        request = {**turn.request, "history": [], "attachments": [], "document": turn.document,
                   **job.work.request(turn.task_values())}
        preparing = asyncio.create_task(self.runs.prepare(request))
        try:
            async for beat in pinging(preparing):
                yield beat
            plan = await preparing
        finally:
            preparing.cancel()
        if lane:
            plan = replace(plan, lane=lane)
        words: list[str] = []
        async with aclosing(self.runs.perform(plan, turn.session)) as events:
            async for event in events:
                if isinstance(event, Run):
                    job.run = event
                elif event["type"] == "text":
                    words.append(event["text"])
                elif event["type"] == "error":
                    words.append(event["message"])
                elif event["type"] != "done":
                    yield event
        run = job.run
        if run is None or run.state.outcome is Outcome.SUPERSEDED:
            return
        # A task that writes hands no words on: its outcome is the document's facts (§4); only a question stays. Nor
        # does one whose reply was closed on a loop (kit.llm.looping): the paragraphs it repeated reached the lawyer
        # as a note of 13.000 characters (task_bench verifica_notifica, rfc/115).
        job.looped = run.state.outcome not in DONE_OUTCOMES and any(c.get("looped") for c in run.metrics.calls)
        job.text, job.question = ("", "") if job.looped else asks(sections("".join(words)))
        if job.asked and job.text and run.state.outcome in DONE_OUTCOMES:
            job.found = {}
            async for event in self._values(run, job.text, job.asked, job.found):
                yield event

    async def _values(self, run: Run, text: str, asked: dict[str, str], found: dict[str, str | None]
                      ) -> AsyncIterator[dict[str, Any]]:
        """The values Claude named, as the 9B's own answer writes them (§2): none for one it does not hold."""
        schema = {"type": "object", "additionalProperties": False, "required": list(asked),
                  "properties": {name: {"type": "string", "maxLength": 300} for name in asked}}
        wanted = "\n".join(f"{name}: {what}" for name, what in asked.items())
        messages = [{"role": "system", "content": VALUES_PROMPT},
                    {"role": "user", "content": f"RISPOSTA:\n{text}\n\nDATI:\n{wanted}"}]
        try:
            async for event in self.runs.scheduler.structured(messages, schema, 128 + 96 * len(asked), run.metrics,
                                                              phase=Phase.VALUES, key=run.plan.place):
                if event.get("type") == "json":
                    data = event["data"] if isinstance(event["data"], dict) else {}
                    found.update({n: v.strip() for n, v in data.items()
                                  if n in asked and isinstance(v, str) and v.strip().casefold() not in NO_VALUE})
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
            while (said := _message(await reader.readline()))[0] in ("call", "text"):
                if said[0] == "call":
                    writer.write(_line({"result": {"text": "Non disponibile in questa prova.", "error": True}}))
                    await writer.drain()
    finally:
        writer.close()
    if said[0] != "reply":
        raise RuntimeError(f"planner worker: {said[1]}")


def _line(message: dict[str, Any]) -> bytes:
    return json.dumps(message, ensure_ascii=False).encode() + b"\n"


def _message(line: bytes) -> tuple[str, Any]:
    """One line from the worker: ("call", {name, input}), ("text", piece), ("reply", text) or ("error", reason)."""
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
    if kind in ("text", "reply") and isinstance(body, str):
        return kind, body
    return "error", body if kind == "error" and isinstance(body, str) else "unreadable"
