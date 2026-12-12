"""The model's slots: who waits for one, who generates in one, and the pings that keep a stream alive meanwhile.

Every generation of a run - the tool loop's steps and the structured calls of the cards and checks - takes a slot
through `slot()`, so the queue, the counters in /health and the token accounting are one policy, here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import OrderedDict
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

HELD_CONVERSATIONS = 256

Job = tuple[list[dict[str, Any]], dict[str, Any], int]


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


def _in_a_row(slots: set[int]) -> bool:
    return max(slots) - min(slots) + 1 == len(slots)


class Scheduler:
    def __init__(self, settings: Settings, llm: LlmClient) -> None:
        self.settings = settings
        self.llm = llm
        self._slots = asyncio.Semaphore(settings.parallel)
        self.placing = settings.intake_slot or settings.intake_prefix
        self.intake_slot = settings.parallel - 1
        self._idle: dict[int, float] = dict.fromkeys(range(settings.parallel), 0.0)
        self._held: OrderedDict[str, int] = OrderedDict()
        # The row of slots set aside for tasks that run at once (`row`): its free slots with when each was last left,
        # and the slot each task last wrote in.
        self._row: dict[int, float] = {}
        self._lanes: dict[str, int] = {}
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

    def _place(self, key: str, intake: bool) -> int:
        """The free model slot for a generation (rfc/046 B2): the intake filter's own (INTAKE_SLOT), else the slot of
        the conversation's last request, else the free one used least recently - the filter's own last, while
        another is free, and first one that keeps the slots in use in a row (`row` says why). Remembered for the
        conversation, but for the filter's own."""
        reserved = self.settings.intake_slot and not self.settings.intake_prefix
        own = intake and reserved
        wanted = [self.intake_slot] if own else [self._held[key]] if key in self._held else []
        chosen = next((n for n in wanted if n in self._idle), None)
        if chosen is None:
            spare = [n for n in self._idle if not (reserved and n == self.intake_slot)] or list(self._idle)
            busy = set(range(self.settings.parallel)) - set(self._idle)
            beside = [n for n in spare if _in_a_row(busy | {n})] or spare
            chosen = min(beside, key=self._idle.__getitem__)
        del self._idle[chosen]
        if key and not own:
            self._held[key] = chosen
            self._held.move_to_end(key)
            if len(self._held) > HELD_CONVERSATIONS:
                self._held.popitem(last=False)
        return chosen

    @asynccontextmanager
    async def row(self, keys: list[str]) -> AsyncIterator[None]:
        """Model slots whose numbers follow one another, set aside for tasks that run at once under `keys`, for as
        long as they run. llama-server (--no-kv-unified) decodes in one batch only slots in a row. Measured on the
        production 9B (12-12-2026, 160 tokens each): one generation 61 tokens/s; two in slots 0 and 1, 58 each; in
        slots 0 and 2, 29 each; four in a row, 51 each. Left to llama-server, two tasks at once fell in a row or not
        by chance, and the readings at once of rfc/115 §4 took as long as one after the other.

        While the row stands, every generation of those tasks is placed in a free slot of it (`_in_row`), and so are
        the ones that name no conversation: their queries and cards. Nothing is set aside for one task, while
        another row stands, when llama-server has no such slots free, or where every generation is placed already
        (`placing`: `_place` keeps the row)."""
        block = [] if self.placing or len(keys) < 2 or self._lanes else await self._free_row(len(keys))
        if not block or self._lanes:
            yield
            return
        self._lanes, self._row = dict(zip(keys, block, strict=True)), dict.fromkeys(block, 0.0)
        try:
            yield
        finally:
            self._lanes, self._row = {}, {}

    async def _free_row(self, n: int) -> list[int]:
        """`n` slots in a row that llama-server is not generating in, beside the ones it is where that can be."""
        try:
            busy = await self.llm.processing()
        except LlmError:
            return []
        rows = [set(range(first, first + n)) for first in range(self.settings.parallel - n + 1)]
        free = [slots for slots in rows if not slots & busy]
        return sorted(min(free, key=lambda slots: not _in_a_row(slots | busy), default=set()))

    async def _in_row(self, key: str) -> int | None:
        """The slot of the standing row for a generation of one of its tasks, or of no conversation: the task's own
        last one, so a correction finds what its reply read, else the one left last. None with no row, for another
        conversation's generation, and when llama-server has since put someone else's in every free slot of the row:
        asked for a slot in use, it would hold the request until that one ends."""
        if not self._row or (key and key not in self._lanes):
            return None
        try:
            taken = await self.llm.processing()
        except LlmError:
            return None
        free = {n: left for n, left in self._row.items() if n not in taken}
        if not free:
            return None
        own = self._lanes.get(key)
        chosen = own if own in free else max(free, key=free.__getitem__)
        del self._row[chosen]
        if key:
            self._lanes[key] = chosen
        return chosen

    @asynccontextmanager
    async def slot(self, key: str = "", *, intake: bool = False) -> AsyncIterator[int | None]:
        """A model slot for one generation: its number when generations are placed here (`key` names the
        conversation, `intake` the filter) or in the row of tasks that run at once (`row`), else None and
        llama-server chooses."""
        self.queued += 1
        try:
            await self._slots.acquire()
        finally:
            self.queued -= 1
        self.generating += 1
        placed: int | None = None
        row = self._row
        try:
            placed = self._place(key, intake) if self.placing else await self._in_row(key)
            row = self._row
            yield placed
        finally:
            if self.placing and placed is not None:
                self._idle[placed] = time.monotonic()
            elif placed is not None and row is self._row:
                row[placed] = time.monotonic()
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
                        metrics.account(item, phase, (time.monotonic() - clock) * 1000)
                        yield item
                    elif isinstance(item, ToolStart):
                        started += 1
                        if started > MAX_CALLS_PER_STEP:
                            raise flood_error(started)
                        yield protocol.status(Step.TOOL_PREP, f"Preparo {item.name}")
                    elif isinstance(item, ToolArgs):
                        if (shown := writing(item, state)) is not None:
                            yield shown
                        if (drafted := drafts.follow(item.name, item.arguments)) is not None:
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
            metrics.account(completion, phase, (time.monotonic() - clock) * 1000)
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
