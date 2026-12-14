"""The model's slots: who waits for one, who generates in which, and the pings that keep a stream alive meanwhile.

Every generation of a run - the tool loop's steps and the structured calls of the cards and checks - takes a slot
through `slot()`, so the queue, the place of each generation, the counters in /health and the token accounting are
one policy, here.

Why the place is chosen here and not by llama-server (rfc/116), each measured on the production 9B on 12-12-2026:
- With --no-kv-unified a decode takes only slots whose numbers follow one another; any other set costs a pass for
  each row. One generation 61 tokens/s; two in slots 0 and 1, 58 each; two in slots 0 and 2, 29 each; four in a row
  51 each. Left to llama-server, two users at once fell in a row or not by chance.
- A prompt is read at 2 620 tokens/s (43 000 tokens, 17.6 s). With --cache-ram, a slot given to another prompt has
  its own saved to RAM, and loaded into whichever slot it is next asked in: 43 000 tokens back in 0.65 s against
  0.52 s in the slot that still held them.
- A prompt held by an idle slot goes to RAM only when the next task starts on the model server
  (--cache-idle-slots). Asked in another slot before that, it is read again from its first token: 13 000 tokens,
  5.3 s, against 0.65 s once a one-token request in the slot left has sent it to RAM (`_set_aside`).
- While a slot reads a prompt, the others write two tokens a second (--batch-size 2048): no place avoids it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import aclosing, asynccontextmanager
from typing import Any

from .. import protocol
from ..kit.config import Settings
from ..kit.llm import (
    STEP_MARGIN_TOKENS,
    Completion,
    LlmClient,
    LlmError,
    ToolArgs,
    ToolCall,
    ToolStart,
    model_json,
    structured_tokens,
)
from ..protocol import Step
from ..tools import offered
from .drafts import Drafts
from .runstate import Phase, RunMetrics, RunState

HEARTBEAT_S = 15.0
STRUCTURED_SAMPLING = {"temperature": 0.3, "top_p": 0.8, "top_k": 20, "min_p": 0.0}
MAX_CALLS_PER_STEP = 8
RESAMPLE_SAMPLING = {"presence_penalty": 1.5}
WORDS_PER_PROGRESS_LINE = 50
TOOL_CALL_ERROR = "tool call"
FLOOD_MARK = "flood"

# A conversation that wrote in a slot less than this ago is likely to write again: its slot is kept for it, and
# another conversation's is chosen beside it (a turn's 9B tasks follow one another across Claude's rounds).
HOME_S = 300.0
SET_ASIDE_TIMEOUT_S = 15.0

Job =tuple[list[dict[str, Any]], dict[str, Any], int]


class StructuredOutputError(LlmError):
    """Generation completed without a usable structured value."""

_TITLE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.){2,90})"')
_WORDS_SO_FAR = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)')
_VERB = {"create_document": "Scrivo", "add_page": "Aggiungo una pagina a", "update_block": "Riscrivo un blocco di",
         "insert_block": "Aggiungo un blocco a"}


def _constrained_call(text: str, names: list[str], cut: bool) -> list[ToolCall]:
    """The call a schema-constrained step wrote: the arguments of the one required tool, or {name, arguments}. The one
    tool's arguments `cut` at the output limit are still its call, for dispatch to keep what they hold whole."""
    try:
        data = model_json(text)
    except ValueError:
        return [ToolCall("", names[0], text)] if cut and len(names) == 1 else []
    if not isinstance(data, dict):
        return []
    if len(names) == 1:
        return [ToolCall("", names[0], text)]
    if data.get("name") in names and isinstance(data.get("arguments"), dict):
        return [ToolCall("", data["name"], json.dumps(data["arguments"], ensure_ascii=False))]
    return []


def flood_error(calls: int) -> LlmError:
    return LlmError(f"{TOOL_CALL_ERROR} {FLOOD_MARK}: {calls} calls in one step")


def is_flood(error: LlmError) -> bool:
    return FLOOD_MARK in str(error)


def words_so_far(words: int) -> str:
    """The measured part of a progress line: how much is written, never a percentage of what is not."""
    return f"circa {words} parole finora"


def _progress(state: RunState, label: str, where: str, words: int) -> dict[str, Any] | None:
    """A writing status when its label, its place or its words (by WORDS_PER_PROGRESS_LINE) changed, else None."""
    key = (label, where, words // WORDS_PER_PROGRESS_LINE)
    if state.writing == key:
        return None
    state.writing = key
    return protocol.status(Step.WRITING, label, f"{where} · {words_so_far(words)}" if where else words_so_far(words))


def writing(item: ToolArgs, state: RunState) -> dict[str, Any] | None:
    """What the model is writing right now, from the tool call's arguments so far: the document, the page it is on
    and about how many words. A status when that changed, else None."""
    titles = [t.replace('\\"', '"') for t in _TITLE.findall(item.arguments)]
    words = sum(len(t.split()) for t in _WORDS_SO_FAR.findall(item.arguments))
    if item.name == "create_document" and titles:
        label = f"Scrivo «{titles[0]}»"
        where = (f"pagina {len(titles) - 1}: «{titles[-1]}»" if len(titles) > 1 else "intestazione")
    elif titles:
        label, where = f"{_VERB.get(item.name, 'Preparo')} il documento", f"«{titles[-1]}»"
    else:
        label, where = f"{_VERB.get(item.name, 'Preparo')} il documento", ""
    return _progress(state, label, where, words)


def drafting(text: str, state: RunState) -> dict[str, Any] | None:
    """While a step's text is written but not shown yet (it waits for its checks): about how many words so far, once
    there are enough to count - a line said before a tool call stays quiet. Not "the reply": it may be narration."""
    words = len(text.split())
    if words < WORDS_PER_PROGRESS_LINE:
        return None
    return _progress(state, "Preparo il testo da verificare", "", words)


def _rows(slots: set[int]) -> int:
    """How many rows of following numbers the slots make: the passes llama-server needs to decode them at once."""
    return sum(n - 1 not in slots for n in slots)


class Scheduler:
    def __init__(self, settings: Settings, llm: LlmClient) -> None:
        self.settings = settings
        self.llm = llm
        self._slots = asyncio.Semaphore(settings.parallel)
        self.intake_slot = settings.parallel - 1
        # The free slots with when each was last left, and the conversation whose prompt each slot holds ("" when
        # nobody's: a query, a card, the filter's own).
        self._idle: dict[int, float] = dict.fromkeys(range(settings.parallel), 0.0)
        self._wrote: dict[int, str] = {}
        self.active = 0
        self.generating = 0
        self.queued = 0

    def run_started(self) -> None:
        self.active += 1

    def run_ended(self) -> None:
        self.active -= 1

    def status(self) -> dict[str, int]:
        return {
            "activeRuns": self.active,
            "generating": self.generating,
            "queued": self.queued,
            "slots": self.settings.parallel,
        }

    def waiting(self) -> Iterator[dict[str, Any]]:
        """The status a generation shows before `slot()` when every slot is taken."""
        if self._slots.locked():
            yield protocol.status(Step.QUEUED, "In attesa di uno slot libero del modello")

    async def _until_free(self) -> AsyncIterator[dict[str, Any]]:
        """What a generation shows before it takes a slot: the queued status, then pings while it waits."""
        for event in self.waiting():
            yield event
        async for ping in self.queue():
            yield ping

    async def queue(self) -> AsyncIterator[dict[str, Any]]:
        """Pings while every slot is taken, so the app's stream stays alive in the queue; `slot()` follows."""
        while self._slots.locked():
            free = asyncio.ensure_future(self._free())
            try:
                done, _ = await asyncio.wait({free}, timeout=HEARTBEAT_S)
            finally:
                free.cancel()
            if not done:
                yield protocol.PING

    async def _free(self) -> None:
        await self._slots.acquire()
        self._slots.release()

    async def _processing(self) -> set[int]:
        """The slots llama-server says it generates in: the ones placed here, and those of any other client of the
        model server (a bench, a probe), which are never asked for - llama-server holds a request for a slot in use
        until that slot frees. Empty when it does not say."""
        try:
            return await self.llm.processing()
        except LlmError:
            return set()

    def _place(self, key: str, intake: bool, processing: set[int]) -> tuple[int, int | None]:
        """The free model slot for a generation, and the slot to set aside when the conversation leaves its prompt
        there (`_set_aside`). `key` names the conversation, `intake` the filter, whose own slot (INTAKE_SLOT) comes
        first for it and last for the rest. Who generates now are the slots placed here and `processing`. In this
        order, the slot chosen:
        - leaves the slots that generate in the fewest rows, each of which llama-server decodes in a pass of its own;
        - still holds this conversation's prompt;
        - does not hold the prompt of another conversation that wrote within HOME_S;
        - is beside such conversations' slots, so two users who write in turn are neighbours when they overlap;
        - was left the longest ago."""
        reserved = self.settings.intake_slot and not self.settings.intake_prefix
        own = intake and reserved
        now = time.monotonic()
        busy = set(range(self.settings.parallel)) - set(self._idle) | processing
        free = [n for n in self._idle if n not in processing] or list(self._idle)
        spare = [n for n in free if not (reserved and n == self.intake_slot)] or free
        held = None if own or not key else next((n for n, who in self._wrote.items() if who == key), None)
        homes = {n for n, who in self._wrote.items() if who and who != key and now - self._idle.get(n, now) <= HOME_S}
        if own and self.intake_slot in free:
            chosen = self.intake_slot
        else:
            chosen = min(spare, key=lambda n: (_rows(busy | {n}), n != held, n in homes, _rows(busy | homes | {n}),
                                               self._idle[n]))
        del self._idle[chosen]
        leaves = held is not None and held != chosen and held in self._idle
        if leaves:
            self._wrote[held] = ""
        self._wrote[chosen] = "" if own else key
        return chosen, held if leaves and held not in processing else None

    async def _set_aside(self, slot: int) -> None:
        """Sends to RAM the prompt a conversation leaves in `slot` when its generation is placed elsewhere: a
        one-token request there makes llama-server save the slot's state (--cache-ram) and load it where that prompt
        is asked next. Left in the idle slot, it is read again from its first token unless another task started on
        the model server meanwhile. The request takes the slot as a generation does while it runs; when it fails
        the prompt is read again, and nothing else changes."""
        left = self._idle.pop(slot)
        try:
            async with asyncio.timeout(SET_ASIDE_TIMEOUT_S), self._slots:
                await self.llm.set_aside(slot)
        except (LlmError, TimeoutError, OSError) as e:
            logging.getLogger(__name__).warning("slot %d not set aside: %s", slot, e)
        finally:
            self._idle[slot] = left

    @asynccontextmanager
    async def slot(self, key: str = "", *, intake: bool = False) -> AsyncIterator[int]:
        """A model slot for one generation, chosen here (`_place`): `key` names the conversation, `intake` the
        filter."""
        self.queued += 1
        try:
            await self._slots.acquire()
        finally:
            self.queued -= 1
        self.generating += 1
        placed: int | None = None
        try:
            placed, left = self._place(key, intake, await self._processing())
            if left is not None:
                await self._set_aside(left)
            yield placed
        finally:
            if placed is not None:
                self._idle[placed] = time.monotonic()
            self.generating -= 1
            self._slots.release()

    def in_language(self, sampling: dict[str, Any] | None, english_draft: bool) -> dict[str, Any] | None:
        """`sampling` for text in the document's language: for a document asked for in English, without the push
        away from English words (the model's language_bias otherwise applies, as llm.stream sets it)."""
        return {**(sampling or {}), "logit_bias": self.llm.english_bias} if english_draft else sampling

    async def generate(self, messages: list[dict[str, Any]], state: RunState, metrics: RunMetrics,
                       max_tokens: int | None = None, *, phase: Phase, key: str = "",
                       required: frozenset[str] = frozenset()) -> AsyncIterator[Any]:
        """One step of the tool loop: statuses and text as they come, then the Completion. `max_tokens` is what
        the slot has left for the step (admission.fit), the whole reserve when None; `phase` names it in the log,
        `key` the conversation (placement); `required`, when given, the tools one of which this step must call."""
        async for event in self._until_free():
            yield event
        async with self.slot(key) as placed:
            yield protocol.status(Step.THINKING, "Sto elaborando")
            sampling = self.in_language(RESAMPLE_SAMPLING if state.resampled and not state.split else None,
                                        state.english_draft)
            tools = offered(state.reading, self.settings, state.app)
            choice = "none" if state.answer_now else None
            if required and not state.answer_now:
                tools = [t for t in tools if t["function"]["name"] in required]
                if not tools:
                    raise LlmError("requested tool is unavailable for this run")
                choice = "required"
            # A required tool can still come back as prose from the local parser: tool_choice alone does not bind
            # it. On the one delivery retry, constrain the call itself and submit it to the same gates - told what
            # they refused last, or it writes the same call again.
            schema = None
            names = [t["function"]["name"] for t in tools] if choice == "required" else []
            if names and state.repair_attempts["edit_delivery"]:
                refused = " ".join(dict.fromkeys(message for name, _, message in sorted(state.refused_last)
                                                 if name in names))
                fix = f"La stessa chiamata verrebbe rifiutata di nuovo: {refused} " if refused else ""
                if len(names) == 1:
                    schema = tools[0]["function"]["parameters"]
                    instruction = (f"Produci solo gli argomenti JSON per {names[0]}. {fix}"
                                   "Completa il documento con i dati richiesti e i segnaposto per quelli mancanti. "
                                   f"Schema: {json.dumps(schema, ensure_ascii=False)}")
                else:
                    schema = {"anyOf": [{"type": "object", "required": ["name", "arguments"], "properties": {
                        "name": {"const": t["function"]["name"]}, "arguments": t["function"]["parameters"]}}
                        for t in tools]}
                    uses = "; ".join(f"{t['function']['name']}: {t['function']['description'].split('. ')[0]}"
                                     for t in tools)
                    instruction = ("Produci solo la chiamata JSON {\"name\": ..., \"arguments\": {...}} che applica "
                                   f"la modifica richiesta al documento aperto, con uno di questi strumenti. {uses}. "
                                   f"{fix}").rstrip()
                messages = [*messages, {"role": "user", "content": instruction}]
                tools, choice = [], None
            stream = self.llm.stream(messages, tools, max_tokens or self.settings.max_output_tokens, sampling,
                                     schema=schema, tool_choice=choice, slot=placed)
            started = 0
            drafts = Drafts()
            heartbeat = clock = time.monotonic()
            try:
                async for item in stream:
                    if isinstance(item, Completion):
                        if schema is not None and names and not item.tool_calls:
                            item.tool_calls = _constrained_call(item.text, names, item.finish_reason == "length")
                            item.text = ""
                        metrics.account(item, phase, (time.monotonic() - clock) * 1000, placed)
                        yield item
                    elif isinstance(item, ToolStart):
                        started += 1
                        if started > MAX_CALLS_PER_STEP:
                            raise flood_error(started)
                        yield protocol.status(Step.TOOL_PREP, f"Preparo {item.name}")
                    elif isinstance(item, ToolArgs):
                        if (shown := writing(item, state)) is not None:
                            yield shown
                        if (drafted := drafts.follow(item.name, item.arguments, item.index)) is not None:
                            yield drafted
                    elif schema is None:
                        yield protocol.text(item)
                    elif time.monotonic() - heartbeat >= HEARTBEAT_S:
                        heartbeat = time.monotonic()
                        yield protocol.PING
            except Exception:
                metrics.failed(phase, (time.monotonic() - clock) * 1000)
                raise
            finally:
                await stream.aclose()

    async def structured(self, messages: list[dict[str, Any]], schema: dict[str, Any], max_tokens: int,
                         metrics: RunMetrics, sampling: dict[str, Any] | None = None,
                         progress: tuple[Step, str] | None = None, *, phase: Phase, key: str = "",
                         intake: bool = False, tools: list[dict[str, Any]] | None = None,
                         generation_timeout_s: float | None = None, english_draft: bool = False
                         ) -> AsyncIterator[dict[str, Any]]:
        """One schema-constrained generation in a model slot: pings while it writes - or, with `progress`, that
        status with about how many words are written so far - then {"type": "json", ...}. `key` and `intake`
        place it (slot); `tools` are in the prompt and never called, as in the run's own requests (rfc/046 B2b);
        `english_draft` when it writes text of a document asked for in English (in_language).
        Raises LlmError when the output is cut or does not parse."""
        if await structured_tokens(self.llm, messages, schema) + max_tokens > self.settings.ctx_per_slot - STEP_MARGIN_TOKENS:
            raise LlmError("structured request exceeds the context budget")
        async for event in self._until_free():
            yield event
        async with self.slot(key, intake=intake) as placed, asyncio.timeout(generation_timeout_s):
            completion = Completion()
            beat = clock = time.monotonic()
            written: list[str] = []
            stream = self.llm.stream(messages, tools or [], max_tokens,
                                     self.in_language(sampling or STRUCTURED_SAMPLING, english_draft), schema,
                                     tool_choice="none" if tools else None, slot=placed)
            try:
                async for item in stream:
                    if isinstance(item, Completion):
                        completion = item
                        continue
                    if isinstance(item, str):
                        written.append(item)
                    if time.monotonic() - beat > HEARTBEAT_S:
                        beat = time.monotonic()
                        words = len("".join(written).split())
                        yield (protocol.status(progress[0], progress[1], words_so_far(words))
                               if progress is not None and words else protocol.PING)
            except Exception:
                metrics.failed(phase, (time.monotonic() - clock) * 1000)
                raise
            finally:
                await stream.aclose()
            metrics.account(completion, phase, (time.monotonic() - clock) * 1000, placed)
        if completion.finish_reason == "length":
            raise StructuredOutputError("structured output cut at the length limit")
        try:
            yield {"type": "json", "data": model_json(completion.text)}
        except json.JSONDecodeError as e:
            raise StructuredOutputError(f"structured output is not JSON: {e}") from e

    async def gather(self, jobs: list[Job], metrics: RunMetrics, *, phase: Phase) -> AsyncIterator[dict[str, Any]]:
        """Several structured generations at once, one model slot each: pings while they run and, as each ends,
        {"type": "part", "index": i, "data": its JSON or None when it failed}."""
        async def one(messages: list[dict[str, Any]], schema: dict[str, Any], tokens: int) -> Any:
            async with aclosing(self.structured(messages, schema, tokens, metrics, phase=phase)) as events:
                async for event in events:
                    if event["type"] == "json":
                        return event["data"]
            return None

        tasks = [asyncio.create_task(one(*job)) for job in jobs]
        try:
            pending: set[asyncio.Task[Any]] = set(tasks)
            while pending:
                done, pending = await asyncio.wait(pending, timeout=HEARTBEAT_S)
                for task in sorted(done, key=tasks.index):
                    error = task.exception()
                    if error is not None:
                        logging.getLogger(__name__).error("structured part failed: %s", error)
                    yield {"type": "part", "index": tasks.index(task), "data": None if error else task.result()}
                if pending:
                    yield protocol.PING
        finally:
            for task in tasks:
                task.cancel()


def background(events: AsyncIterator[dict[str, Any]]) -> asyncio.Task[list[dict[str, Any]]]:
    """A step whose cards are wanted later, run now in its own slot: its events, without the pings and
    statuses, when it ends."""
    async def run() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        async with aclosing(events) as it:
            async for event in it:
                if event["type"] not in ("ping", "status"):
                    out.append(event)
        return out

    return asyncio.create_task(run())


async def first_structured(lanes: list[tuple[str, Scheduler, float]], messages: list[dict[str, Any]],
                           schema: dict[str, Any], max_tokens: int, metrics: RunMetrics,
                           sampling: dict[str, Any] | None = None,
                           accept: Callable[[Any], Any] = lambda data: True, *,
                           phase: Phase) -> tuple[str, Any] | None:
    """The JSON of the first lane, in order, that writes one `accept` takes within the lane's seconds, with that
    lane's name; None when none does. A lane that fails is logged, never passed over silently (rfc/019)."""
    for name, scheduler, timeout_s in lanes:
        try:
            async with asyncio.timeout(timeout_s):
                async with aclosing(scheduler.structured(messages, schema, max_tokens, metrics, sampling,
                                                         phase=phase)) as events:
                    async for event in events:
                        if event.get("type") == "json":
                            if accept(event["data"]):
                                return name, event["data"]
                            logging.getLogger(__name__).warning("%s lane wrote an unusable answer", name)
                            break
        except (TimeoutError, LlmError, OSError, ValueError, TypeError):
            logging.getLogger(__name__).warning("%s lane unavailable", name, exc_info=True)
    return None


async def merged(streams: list[AsyncIterator[Any]]) -> AsyncIterator[Any]:
    """The events of several streams running at once, each as it comes. One that fails ends the others, and its
    error is raised here; every stream is closed when this one is."""
    if len(streams) == 1:
        async with aclosing(streams[0]) as events:
            async for event in events:
                yield event
        return
    ready: asyncio.Queue[Any] = asyncio.Queue()

    async def pump(stream: AsyncIterator[Any]) -> None:
        async with aclosing(stream) as events:
            async for event in events:
                ready.put_nowait(event)

    tasks = [asyncio.create_task(pump(stream)) for stream in streams]
    for task in tasks:
        task.add_done_callback(ready.put_nowait)
    try:
        running = len(tasks)
        while running:
            item = await ready.get()
            if isinstance(item, asyncio.Task) and item in tasks:
                running -= 1
                item.result()
            else:
                yield item
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def pinging(task: asyncio.Task[Any]) -> AsyncIterator[dict[str, Any]]:
    """Pings until the task ends."""
    while not task.done():
        await asyncio.wait({task}, timeout=HEARTBEAT_S)
        if not task.done():
            yield protocol.PING
