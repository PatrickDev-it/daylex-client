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
from ..kit.llm import STEP_MARGIN_TOKENS, Completion, LlmClient, LlmError, ToolArgs, ToolStart, structured_tokens
from ..protocol import Step
from ..tools import offered
from .runstate import Phase, RunMetrics, RunState

HEARTBEAT_S = 15.0
# How a structured generation samples unless it names its own sampling (cards, checks, plans).
STRUCTURED_SAMPLING = {"temperature": 0.3, "top_p": 0.8, "top_k": 20, "min_p": 0.0}
MAX_CALLS_PER_STEP = 8  # more in one message is a repetition loop, not a plan
# A resample follows a degenerate step (usually a repetition loop): penalise repeats then only, since exact copies
# of names and figures are what edits normally need. Not after a split: a long legitimate JSON repeats its keys.
RESAMPLE_SAMPLING = {"presence_penalty": 1.5}
WORDS_PER_PROGRESS_LINE = 50  # measured draft growth, never a fabricated percentage or a committed edit
# What the model server's refusal of a tool call says, and the word that tells a repetition loop (ours) from it:
# runs.py samples the step again on either.
TOOL_CALL_ERROR = "tool call"
FLOOD_MARK = "flood"

# How many conversations the placement remembers the model slot of (rfc/046 B2): a few for each slot.
HELD_CONVERSATIONS = 256

# Structured generations run at once (_gather), one slot each: one job's events and result.
Job = tuple[list[dict[str, Any]], dict[str, Any], int]

_TITLE = re.compile(r'"title"\s*:\s*"((?:[^"\\]|\\.){2,90})"')
_WORDS_SO_FAR = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\.)*)')
_VERB = {"create_document": "Scrivo", "add_page": "Aggiungo una pagina a", "update_block": "Riscrivo un blocco di",
         "insert_block": "Aggiungo un blocco a"}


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
    return _progress(state, "Sto scrivendo", "", words)


class Scheduler:
    def __init__(self, settings: Settings, llm: LlmClient) -> None:
        self.settings = settings
        self.llm = llm
        self._slots = asyncio.Semaphore(settings.parallel)
        # rfc/046 B2: with an intake switch on, every generation is placed here in a model slot known to be free
        # (id_slot) - llama-server holds a request for a busy slot until that slot frees, so none is asked blindly.
        self.placing = settings.intake_slot or settings.intake_prefix
        self.intake_slot = settings.parallel - 1
        self._idle: dict[int, float] = dict.fromkeys(range(settings.parallel), 0.0)  # free slot -> when it freed
        self._held: OrderedDict[str, int] = OrderedDict()  # conversation -> the slot of its last request
        self.active = 0  # runs between run_started and run_ended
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
        # Waits for a slot without taking it: the queue's pings must not hold one.
        await self._slots.acquire()
        self._slots.release()

    def _place(self, key: str, intake: bool) -> int:
        """The free model slot for a generation (rfc/046 B2): the intake filter's own (INTAKE_SLOT), else the slot of
        the conversation's last request, else the free one used least recently - the filter's own last, while
        another is free. Remembered for the conversation, but for the filter's own."""
        reserved = self.settings.intake_slot and not self.settings.intake_prefix
        own = intake and reserved
        wanted = [self.intake_slot] if own else [self._held[key]] if key in self._held else []
        chosen = next((n for n in wanted if n in self._idle), None)
        if chosen is None:
            spare = [n for n in self._idle if not (reserved and n == self.intake_slot)] or list(self._idle)
            chosen = min(spare, key=self._idle.__getitem__)
        del self._idle[chosen]
        if key and not own:
            self._held[key] = chosen
            self._held.move_to_end(key)
            if len(self._held) > HELD_CONVERSATIONS:
                self._held.popitem(last=False)
        return chosen

    @asynccontextmanager
    async def slot(self, key: str = "", *, intake: bool = False) -> AsyncIterator[int | None]:
        """A model slot for one generation: its number when generations are placed here (`key` names the
        conversation, `intake` the filter), else None and llama-server chooses."""
        self.queued += 1
        try:
            await self._slots.acquire()
        finally:
            self.queued -= 1
        self.generating += 1
        placed = self._place(key, intake) if self.placing else None
        try:
            yield placed
        finally:
            if placed is not None:
                self._idle[placed] = time.monotonic()
            self.generating -= 1
            self._slots.release()

    async def generate(self, messages: list[dict[str, Any]], state: RunState, metrics: RunMetrics,
                       max_tokens: int | None = None, *, phase: Phase, key: str = "") -> AsyncIterator[Any]:
        """One step of the tool loop: statuses and text as they come, then the Completion. `max_tokens` is what
        the slot has left for the step (admission.fit), the whole reserve when None; `phase` names it in the log,
        `key` the conversation (placement)."""
        async for event in self._until_free():
            yield event
        async with self.slot(key) as placed:
            # A heartbeat for the activity line (quiet), not a step of the progress card.
            yield protocol.status(Step.THINKING, "Sto elaborando")
            sampling = RESAMPLE_SAMPLING if state.resampled and not state.split else None
            # Stable throughout a run; the reading lane never exposes writes, exports or external sends.
            tools = offered(state.reading, self.settings)
            # The same list even when the model must answer now: a changed one would read the slot again.
            choice = "none" if state.answer_now else None
            stream = self.llm.stream(messages, tools, max_tokens or self.settings.max_output_tokens, sampling,
                                     tool_choice=choice, slot=placed)
            started = 0
            clock = time.monotonic()
            try:
                async for item in stream:
                    if isinstance(item, Completion):
                        metrics.account(item, phase, (time.monotonic() - clock) * 1000)
                        yield item
                    elif isinstance(item, ToolStart):
                        started += 1
                        if started > MAX_CALLS_PER_STEP:
                            # A repetition loop (the same replace_text a hundred times) runs into the output
                            # limit and comes back as one unparseable call: stop it now, not 4096 tokens later.
                            raise flood_error(started)
                        yield protocol.status(Step.TOOL_PREP, f"Preparo {item.name}")
                    elif isinstance(item, ToolArgs):
                        if (shown := writing(item, state)) is not None:
                            yield shown
                    else:
                        yield protocol.text(item)
            except Exception:
                metrics.failed(phase, (time.monotonic() - clock) * 1000)
                raise
            finally:
                await stream.aclose()

    async def structured(self, messages: list[dict[str, Any]], schema: dict[str, Any], max_tokens: int,
                         metrics: RunMetrics, sampling: dict[str, Any] | None = None,
                         progress: tuple[Step, str] | None = None, *, phase: Phase, key: str = "",
                         intake: bool = False, tools: list[dict[str, Any]] | None = None
                         ) -> AsyncIterator[dict[str, Any]]:
        """One schema-constrained generation in a model slot: pings while it writes - or, with `progress`, that
        status with about how many words are written so far - then {"type": "json", ...}. `key` and `intake`
        place it (slot); `tools` are in the prompt and never called, as in the run's own requests (rfc/046 B2b).
        Raises LlmError when the output is cut or does not parse."""
        if await structured_tokens(self.llm, messages, schema) + max_tokens > self.settings.ctx_per_slot - STEP_MARGIN_TOKENS:
            raise LlmError("structured request exceeds the context budget")
        async for event in self._until_free():
            yield event
        async with self.slot(key, intake=intake) as placed:
            completion = Completion()
            beat = clock = time.monotonic()
            written: list[str] = []
            stream = self.llm.stream(messages, tools or [], max_tokens, sampling or STRUCTURED_SAMPLING, schema,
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
            raise LlmError("structured output cut at the length limit")
        try:
            yield {"type": "json", "data": json.loads(completion.text)}
        except json.JSONDecodeError as e:
            raise LlmError(f"structured output is not JSON: {e}") from e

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


async def pinging(task: asyncio.Task[Any]) -> AsyncIterator[dict[str, Any]]:
    """Pings until the task ends."""
    while not task.done():
        await asyncio.wait({task}, timeout=HEARTBEAT_S)
        if not task.done():
            yield protocol.PING
