"""Agent runs: the façade the API talks to, and the tool loop.

A run is admitted by a preflight that proves it can finish (admission.py), then steps: the model writes in a slot
(scheduler.py), its calls pass the gates and run (gates.py, dispatch.py), and a reply with no calls passes the
second passes (hooks.py). The structured phases around the loop - analysis, critique, matrix, the checks on a
precedent, the norms card - are in pipeline.py.

Nothing outlives its run. Pending tool futures, the session entry and the model slot are all released in
`finally`, whether the run finished, failed, was replaced by a new run on the same thread, or the app disconnected
(Esc).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .. import protocol
from ..casefile.case_retrieval import CaseProvider
from ..casefile.fascicolo import AttachmentError, Store
from ..casefile.provenance import CaseFile
from ..casefile.references import verified_source_links
from ..kit.config import CASE_RETRIEVAL_MODE, RETRIEVAL_MODE, Settings, retrieval_env
from ..kit.llm import TOOL_MARKUP, Completion, LlmClient, LlmError
from ..kit.rules import system_note
from ..legal import router, terms
from ..legal.library import Library
from ..protocol import MAX_PAGE_WORDS, Step
from ..tools import capability_catalog, offered
from .admission import CHARS_PER_TOKEN, DEGRADED, WRITE_ROOM_TOKENS, Admission, PreflightError, opening
from .capability import CapabilityGate
from .checks import edits, writes
from .context import READ_SYSTEM_PROMPT, SYSTEM_PROMPT
from .dispatch import Dispatcher, Superseded
from .gates import Kind
from .hooks import FollowUp, amend, follow_up, probe
from .intents import proceeds
from .pipeline import ANSWERED, Phases
from .progressive import Draft
from .repair import replace_candidate, shown_note
from .runstate import Outcome, Phase, Plan, Run, RunMetrics, RunState, Session
from .scheduler import HEARTBEAT_S, TOOL_CALL_ERROR, Scheduler, drafting, is_flood, pinging
from .scope import IntentGate
from .situations import Say, Situation, preflight
from .voice import Voice

__all__ = ["Plan", "PreflightError", "RunManager"]

# The model may take this long to come up after the service starts, and is asked this often meanwhile.
WARM_UP_TIMEOUT_S = 300.0
WARM_UP_POLL_S = 2
MAX_REPEATS = 3
MAX_RESAMPLES = 3
MAX_CONSULT_REFUSED = 2
# The tools stay in the list (rfc/003): the note says they are closed, the gate refuses them.
CONSULT_CLOSED_NOTE = system_note("le consultazioni sono chiuse per questa richiesta: non chiamare più gli strumenti che "
                                  "cercano nelle fonti o negli allegati, verrebbero rifiutati. Svolgi ora la richiesta "
                                  "con i fatti, i passi e le fonti che hai già qui sopra.")
ANSWER_NOW_NOTE = system_note("non puoi più usare strumenti in questa richiesta: ogni chiamata verrebbe rifiutata. "
                              "Rispondi ora all'avvocato in chat con i fatti, i passi e le fonti che hai già qui "
                              "sopra, e di' chiaramente cosa non hai potuto verificare.")
# Steps in a row that only re-send text the document already has, before the run ends as done.
MAX_IDLE_STEPS = 2
FLOOD_NOTE = system_note("stavi ripetendo la stessa chiamata molte volte di seguito, quindi non è stato modificato "
                         "nulla. Fai UNA sola chiamata per messaggio: per inserire più dati nello stesso paragrafo usa "
                         "un solo update_block con il testo completo del paragrafo.")
# llama-server's parse error for arguments cut off mid-string by max_tokens. A "missing closing quote" early in
# the arguments (column 520) is a malformed string, not a cut: sampling again fixes it, splitting does not.
_TRUNCATED = re.compile(r"unexpected end of input|column (?:[6-9]\d{3}|\d{5,})")
SPLIT_NOTE = system_note("la chiamata era troppo lunga ed è stata troncata, quindi non è stato creato nulla. Rifalla "
                         "in più passaggi, UNA chiamata per messaggio: ora create_document con la sola prima pagina, "
                         f"al massimo {MAX_PAGE_WORDS} parole; poi, dopo il risultato, add_page per ciascuna delle "
                         f"altre pagine, una alla volta, ognuna al massimo {MAX_PAGE_WORDS} parole. Contenuto "
                         "completo, nessuna pagina persa.")
# The model reached twice for a tool the app does not have: what the voice is told is missing.
UNKNOWN_TOOL_FACT = "il lavoro richiede uno strumento che l'app non ha"
# Invariants exhausted after part of the answer was shown (rfc/040): what the voice is told.
SHOWN_FACT = "la parte della risposta già mostrata è verificata e resta; il seguito non viene mostrato"


class RunManager:
    def __init__(self, settings: Settings, llm: LlmClient, library: Library, store: Store,
                 today: Callable[[], str] = terms.today, *, intent_scheduler: Scheduler | None = None) -> None:
        self.settings = settings
        self.llm = llm
        self.library = library
        self.store = store
        from ..kit.ingestion import IngestionQueue
        self.ingestion = IngestionQueue()
        self._sessions: dict[str, Session] = {}
        self._prewarms: set[asyncio.Task[tuple[str, int]]] = set()  # held until they end: a bare task may be collected
        self.scheduler = Scheduler(settings, llm)
        self.admission = Admission(settings, llm, library, store, today)
        self.voice = Voice(self.scheduler, settings)
        self.phases = Phases(self.scheduler, self.admission, library, store, voice=self.voice)
        self.dispatcher = Dispatcher(settings, library, store)
        self.capability: CapabilityGate | None = None
        self.intent = IntentGate(intent_scheduler or self.scheduler,
                                 capability_catalog(settings) + "\n" + self.dispatcher.web.description,
                                 full_web=self.dispatcher.web.mode == "brave" and bool(settings.brave_search_api_key))

    def status(self) -> dict[str, int]:
        return self.scheduler.status()

    async def health(self) -> dict[str, Any]:
        legal = await asyncio.to_thread(self.library.stats) if self.library.available else {}
        return {"ok": await self.llm.healthy(), **self.status(), "legalSources": self.library.available,
                "legalBuiltAt": legal.get("built_at"), "languageBias": len(self.llm.language_bias),
                "intentGate": self.settings.intent_gate_mode, "webSearch": self.dispatcher.web.mode,
                "documentReviewConfigured": bool(self.settings.grammar_url),
                "intentModel": self.settings.capability_model or self.settings.model,
                "intentIsolated": self.intent.scheduler is not self.scheduler,
                "readingWorkflow": self.settings.reading_workflow,
                "retrievalMode": retrieval_env(RETRIEVAL_MODE), "caseRetrievalMode": retrieval_env(CASE_RETRIEVAL_MODE)}

    async def warm_up(self, timeout_s: float = WARM_UP_TIMEOUT_S) -> bool:
        """Warm the first admission prefix once; never saturate all slots ahead of live requests."""
        # A filter that starts as the run's first request (rfc/046 B2b) reads the run's prefix: that one is warmed.
        intent = self.settings.intent_gate_mode != "off" and not self.settings.intake_prefix
        scheduler = self.intent.scheduler if intent else self.scheduler
        prompt = self.intent.system if intent else READ_SYSTEM_PROMPT if self.settings.reading_workflow else SYSTEM_PROMPT
        tools = [] if intent else offered(self.settings.reading_workflow, self.settings)
        deadline = time.monotonic() + timeout_s
        while not await scheduler.llm.healthy():
            if time.monotonic() > deadline:
                return False
            await asyncio.sleep(WARM_UP_POLL_S)
        messages = [{"role": "system", "content": prompt}, {"role": "user", "content": "OK"}]
        try:
            async with asyncio.timeout(max(.1, deadline - time.monotonic())), scheduler.slot(intake=intent) as placed:
                await scheduler.llm.warm(0 if placed is None else placed, messages, tools)
        except (TimeoutError, LlmError, OSError):
            return False
        return True

    async def ready(self) -> None:
        await self.admission.ready()

    async def prepare(self, request: dict[str, Any]) -> Plan:
        preflight: dict[str, int | float] = {}
        calls: tuple[dict[str, Any], ...] = ()
        resolution = None
        if self.settings.intent_gate_mode != "off":
            pages, total = await asyncio.to_thread(self.store.page_samples, request["sessionId"]) \
                if self.store.available else ([], 0)
            started = time.monotonic()
            intent_metrics = RunMetrics()
            # rfc/046 B2b: on the main model, the filter starts as the run's first request and in the slot the run
            # will use, so the run resumes from what the filter read.
            shared = opening(self.settings, request) if (self.settings.intake_prefix
                                                         and self.intent.scheduler is self.scheduler) else None
            decision = await self.intent.assess(request, pages, total, metrics=intent_metrics, shared=shared,
                                                key=request["sessionId"])
            preflight = {"intentMs": round((time.monotonic() - started) * 1000),
                         "intentPromptTokens": intent_metrics.prompt_tokens,
                         "intentCompletionTokens": intent_metrics.completion_tokens}
            logging.getLogger(__name__).info("intent mode=%s purpose=%s capability=%s elapsed_ms=%d",
                self.settings.intent_gate_mode, decision.purpose, decision.capability,
                round((time.monotonic() - started) * 1000))
            calls = tuple(intent_metrics.calls)
            if decision.say is not None and self.settings.intent_gate_mode == "enforce":
                return Plan(session_id=request["sessionId"], history=[], messages=[], prompt_tokens=0,
                            trimmed=[], admission=decision.say, request=str(request.get("prompt") or ""),
                            preflight_metrics=preflight, preflight_calls=calls)
            # The request as the conversation makes it read (rfc/043); counts only, never its words.
            resolution = decision.resolution
            preflight["resolved"] = int(resolution is not None)
            preflight["resolvedTurns"] = len(resolution.recalled) if resolution else 0
        started = time.monotonic()
        plan = await self.admission.prepare(request, resolution)
        preflight["admissionMs"] = round((time.monotonic() - started) * 1000)
        go_ahead = proceeds(str(request.get("prompt") or ""), list(request.get("history") or []))
        preflight["proceedRule"] = int(go_ahead)  # a count, never the words
        return replace(plan, preflight_metrics=preflight, preflight_calls=calls, proceeds=go_ahead)

    # -- the case file -------------------------------------------------------------

    def _case_files(self) -> Store:
        if not self.store.available:
            raise AttachmentError("archivio degli allegati non disponibile su questo server")
        return self.store

    async def add_attachment(self, session_id: str, name: str, mime: str, data: bytes,
                             added: float | None = None) -> dict[str, Any]:
        """One file into the conversation's case file (the upload endpoint and `ingest`)."""
        return await self.ingestion.run(self._case_files().add, session_id, name, mime, data, added)

    async def list_attachments(self, session_id: str) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._case_files().cards, session_id)

    async def delete_attachments(self, session_id: str, ref: str | None = None) -> int:
        """One document (by name or number), or with no `ref` the whole case file: how many went."""
        return await asyncio.to_thread(self._case_files().delete, session_id, ref)

    async def purge_case_files(self) -> int:
        return await asyncio.to_thread(self.store.purge)

    async def _start_reading(self, session_id: str, attachments: list[dict[str, Any]]
                             ) -> tuple[dict[asyncio.Task[dict[str, Any]], str], list[str]]:
        """One task per file with bytes, each with its name, and the names of the files whose bytes cannot be
        decoded. Read in parallel, numbered in the order attached: doc. 1 is the first file the lawyer picked."""
        decoded = []
        rejected = []
        for a in attachments:
            try:
                data = protocol.decode_file(a.get("data") or "")
            except ValueError:
                rejected.append(a["name"])
                continue
            if data:
                decoded.append((a, data))
        # The places are taken together, before any read: an upload of this conversation arriving meanwhile
        # lands after them, never between them.
        places = await asyncio.to_thread(self.store.reserve, session_id, len(decoded))
        jobs = {asyncio.create_task(self.add_attachment(session_id, a["name"], a.get("mimeType", ""), data, place)):
                a["name"] for (a, data), place in zip(decoded, places, strict=True)}
        return jobs, rejected

    async def ingest(self, session_id: str, attachments: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
        """Reads the files a run brought, all at once, with progress for the app; then the run starts."""
        jobs, rejected = await self._start_reading(session_id, attachments)
        if not jobs and not rejected:
            return
        if jobs:
            yield protocol.status(Step.ATTACHMENTS, f"Leggo {len(jobs)} allegati" if len(jobs) > 1
                                  else f"Leggo {next(iter(jobs.values()))}")
        pending = set(jobs)
        done_count = 0
        problems = [f"{name}: il file non è leggibile (non arrivato per intero)" for name in rejected]
        pages = ocr = 0
        try:
            while pending:
                finished, pending = await asyncio.wait(pending, timeout=HEARTBEAT_S, return_when=asyncio.FIRST_COMPLETED)
                if not finished:
                    yield protocol.PING
                    continue
                for task in finished:
                    done_count += 1
                    try:
                        card = task.result()
                        pages += card["pages"]
                        ocr += any("OCR" in n for n in card["notes"])
                        if not card["readable"]:
                            problems.append(f"{card['name']}: {'; '.join(card['notes']) or 'nessun testo'}")
                    except Exception as e:  # noqa: BLE001 - one bad file must not stop the others
                        problems.append(f"{jobs[task]}: {e}")
                if pending:
                    yield protocol.status(Step.ATTACHMENTS, f"Letti {done_count} allegati su {len(jobs)}")
        finally:
            for task in pending:
                task.cancel()
        label = f"Allegati letti: {done_count} file, {pages} pagine" + (f" ({ocr} con OCR)" if ocr else "")
        yield protocol.status(Step.ATTACHMENTS, label, "; ".join(problems))

    # -- running -----------------------------------------------------------------

    def submit_tool_result(self, session_id: str, call_id: str, result: dict[str, Any]) -> bool:
        session = self._sessions.get(session_id)
        future = session.pending.get(call_id) if session else None
        if future is None or future.done():
            return False
        future.set_result(result)
        return True

    async def execute(self, plan: Plan) -> AsyncIterator[dict[str, Any]]:
        previous = self._sessions.get(plan.session_id)
        if previous is not None:
            previous.release()
        if plan.admission is not None:
            self._sessions.pop(plan.session_id, None)
            admission = Run(plan, RunState(messages=[]), RunMetrics(preflight=dict(plan.preflight_metrics),
                                                                   calls=list(plan.preflight_calls)),
                            Session(uuid.uuid4().hex[:12]))
            admission.state.outcome = Outcome.ADMISSION
            self._log(admission, time.monotonic())
            async with aclosing(self.voice.answer(plan.admission, plan.request)) as events:
                async for event in events:
                    yield event
            return
        session = Session(uuid.uuid4().hex[:12])
        self._sessions[plan.session_id] = session
        metrics = RunMetrics(trimmed=list(plan.trimmed), degraded=list(plan.degraded),
                             source_conflicts=plan.source_conflicts, preflight=dict(plan.preflight_metrics),
                             calls=list(plan.preflight_calls))
        run = Run(plan, RunState.start(plan), metrics, session)
        if plan.doc_names:
            run.state.case_file = CaseFile(self.store.pages, plan.session_id, plan.precedents)
        started = time.monotonic()
        if plan.doc_names and self.settings.case_prewarm:
            self._prewarm(plan.session_id)
        self.scheduler.run_started()
        try:
            # aclosing: a disconnect closes the inner generators right here, so the
            # model slot and the llama-server stream are freed now, not at GC time.
            async with aclosing(self._run(run)) as events:
                async for event in events:
                    if event.get("type") == "text" and run.metrics.first_text_s is None:
                        run.metrics.first_text_s = round(time.monotonic() - started, 2)
                    yield event
        except Superseded:
            run.state.outcome = Outcome.SUPERSEDED
        except PreflightError as e:
            # 503: the model did not answer the token count, which is not a full slot.
            run.state.outcome = Outcome.MODEL_ERROR if e.status == 503 else Outcome.CONTEXT_FULL
            async with aclosing(self.voice.speak(preflight(e.status), plan.request, "error",
                                                 metrics=run.metrics)) as events:
                async for event in events:
                    yield event
        except (LlmError, OSError) as e:
            run.state.outcome = Outcome.MODEL_ERROR
            logging.getLogger(__name__).warning("agent generation failed (%s)", type(e).__name__)
            say = Say(Situation.MODEL_ERROR, _applied(run.state))
            async with aclosing(self.voice.speak(say, plan.request, "error", metrics=run.metrics)) as events:
                async for event in events:
                    yield event
        finally:
            if run.state.norms_job is not None:
                run.state.norms_job.cancel()
            self.scheduler.run_ended()
            session.release()
            if self._sessions.get(plan.session_id) is session:
                del self._sessions[plan.session_id]
            self._log(run, started)

    async def _run(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        plan, state, phases = run.plan, run.state, self.phases
        if plan.degraded:
            yield protocol.status(Step.DEGRADED, "Non riesco a usare tutto il materiale",
                                  "; ".join(DEGRADED[key] for key in plan.degraded))
        if plan.trimmed:
            yield protocol.status(Step.CONTEXT_TRIMMED, "Ho ridotto il contesto più vecchio per farlo entrare")
        if self.settings.legal_query_planning:
            async with aclosing(phases.retrieve_law(run)) as events:
                async for event in events:
                    yield event
        if plan.analysis:
            answered = False
            async with aclosing(phases.analyse(run)) as events:
                async for event in events:
                    if event is ANSWERED:
                        answered = True
                    else:
                        yield event
            if answered:
                state.outcome = Outcome.ANALYSIS
                yield protocol.DONE
                return
        if plan.precedents:
            async with aclosing(phases.matrix(run)) as events:
                async for event in events:
                    yield event
        if plan.critique:
            async with aclosing(phases.checklist(run)) as events:
                async for event in events:
                    yield event
        # The request is complete here (matrix and checklist included): what is left of the slot, less the
        # room the later calls take, is what the consultations may fill.
        room = self.admission.limit - await self.admission.count(state.messages) - WRITE_ROOM_TOKENS
        state.consult_room = max(0, room) * CHARS_PER_TOKEN
        if not state.can_consult():
            # No answer fits beside the request: said before the model asks, in the request not yet read.
            state.consult_closed = True
            state.put_in_request(CONSULT_CLOSED_NOTE, state.messages[-1]["content"])
        apart = False  # the next step is a new turn after tool calls, not a text going on from the one shown
        phase = Phase.STEP  # what the next step is for, in the run log: a repair after a reply sent back
        for step in range(1, self.settings.max_steps + 1):
            run.metrics.steps = step
            output = self.settings.max_output_tokens
            if step > 1:
                try:
                    output = await self.admission.fit(state.messages, plan.sources, plan.passages, state.matrix_note,
                                                      plan.history)
                except PreflightError:
                    if not writes(state.calls):
                        raise
                    # What is written stays written: the run ends there instead of failing.
                    say = Say(Situation.CONTEXT_FULL, _applied(state))
                    async with aclosing(self._end(run, Outcome.PARTIAL, say)) as events:
                        async for event in events:
                            yield event
                    return
            completion = Completion()
            last_heartbeat = time.monotonic()
            draft = Draft(plan.doc_names, plan.source_ids, self._streams(run), "".join(state.reply), apart)
            try:
                async with aclosing(self.scheduler.generate(state.messages, state, run.metrics, output,
                                                            phase=Phase.PAGE if state.split else phase,
                                                            key=plan.session_id)) as events:
                    async for event in events:
                        if isinstance(event, Completion):
                            completion = event
                        elif event.get("type") != "text":
                            if event.get("kind") == Step.TOOL_PREP:
                                draft.stop()
                            yield event
                        else:
                            # A step's text stays private until it passes the checks: a sentence at a time while it
                            # is written (rfc/040), else whole once the completed answer passes them.
                            draft.add(event["text"])
                            if (judged := draft.ready()) is not None:
                                try:
                                    found = await probe(phases, run, draft.whole(judged))
                                except Exception:
                                    logging.getLogger(__name__).exception("reply probe failed: shown whole at the end")
                                    draft.stop()
                                    found = None
                                if found is not None:
                                    # The rest waits for the whole reply's checks: they decide, and count, at the end.
                                    run.metrics.held = [*(run.metrics.held or []), found]
                                    draft.stop()
                                elif draft.live:
                                    for shown in self._show(run, draft, judged, writing=True):
                                        last_heartbeat = time.monotonic()
                                        yield shown
                            # Not shown while it is written: how much of it there is, so the wait is not a silence.
                            if not draft.live and (line := drafting(draft.raw, state)) is not None:
                                last_heartbeat = time.monotonic()
                                yield line
                            if time.monotonic() - last_heartbeat >= HEARTBEAT_S:
                                last_heartbeat = time.monotonic()
                                yield protocol.PING
            except LlmError as e:
                # llama-server refuses a tool call whose arguments are not valid JSON;
                # sampling the step once more almost always gives a clean one.
                # A truncated call gets one try more: the first split often still packs everything in page 1.
                message = str(e)
                if TOOL_CALL_ERROR not in message:
                    raise
                truncated = _TRUNCATED.search(message) is not None
                if truncated:
                    run.metrics.capped()
                apart = apart and not draft.shown
                if state.resampled >= MAX_RESAMPLES + int(truncated):
                    if not writes(state.calls):
                        raise
                    # The atto is already in the document: a failed last touch must not end in an error.
                    say = Say(Situation.LAST_EDIT_FAILED, _applied(state))
                    async with aclosing(self._end(run, Outcome.PARTIAL, say, report=False)) as events:
                        async for event in events:
                            yield event
                    return
                state.resampled += 1
                # Part of the step was already shown (rfc/040): the step sampled again goes on from it.
                notes = [shown_note("".join(state.reply))] if draft.shown else []
                status = protocol.status(Step.RETRY, "Riprovo")
                if is_flood(e):
                    notes.append(FLOOD_NOTE)
                elif truncated:
                    # Cut off at the output limit (a whole parere in one create_document): sampling
                    # again only hits the same wall, so the work is split across messages.
                    state.split = True
                    notes.append(SPLIT_NOTE)
                    status = protocol.status(Step.SPLIT, "Divido il documento in più passaggi")
                if notes:
                    state.messages.append({"role": "user", "content": "\n\n".join(notes)})
                yield status
                continue
            if not completion.tool_calls:
                if state.answer_now and TOOL_MARKUP in completion.text:
                    # A call written as text where none is parsed: no answer, and nothing of it is shown.
                    async with aclosing(self._end(run, Outcome.STUCK, Say(Situation.STUCK))) as events:
                        async for event in events:
                            yield event
                    return
                completion.text = draft.review(completion.text)
                again: FollowUp | None = None
                # The checks judge the reply the lawyer would read: what is shown, then this step's text.
                whole = replace(completion, text=draft.whole(completion.text))
                async with aclosing(follow_up(phases, run, whole)) as events:
                    async for event in events:
                        if isinstance(event, FollowUp):
                            again = event
                        else:
                            yield event
                if (again is not None and not again.exhausted and again.phase == Phase.PROVENANCE_REPAIR
                        and self.settings.targeted_repair):
                    amended: dict[str, Completion] = {}
                    async with aclosing(amend(phases, run, completion, whole.text, amended)) as events:
                        async for event in events:
                            yield event
                    if "completion" in amended:
                        completion, again = amended["completion"], None
                if again is not None:
                    if again.exhausted:
                        if state.reply:
                            # What is shown passed the checks and stays; the voice says the rest is not shown.
                            say = Say(Situation.UNVERIFIED_REFERENCES, SHOWN_FACT)
                            async with aclosing(self._end(run, Outcome.PARTIAL, say, report=False)) as events:
                                async for event in events:
                                    yield event
                            return
                        state.outcome = Outcome.STUCK
                        async with aclosing(self.voice.speak(Say(Situation.UNVERIFIED_REFERENCES), plan.request,
                                                             "error", metrics=run.metrics)) as events:
                            async for event in events:
                                yield event
                        return
                    if state.norms_job is not None:
                        state.norms_job.cancel()
                        state.norms_job = None
                    replace_candidate(state.messages, plan, completion.text, again.note, "".join(state.reply))
                    apart = apart and not draft.shown
                    phase = again.phase
                    yield again.status
                    continue
                if completion.text:
                    for shown in self._show(run, draft, completion.text):
                        yield shown
                cut = completion.finish_reason == "length"
                ending = Say(Situation.LENGTH_LIMIT) if cut else None
                outcome = Outcome.PARTIAL if cut else Outcome.DONE
                async with aclosing(self._end(run, outcome, ending, norms=True)) as events:
                    async for event in events:
                        yield event
                return
            if draft.shown:
                run.metrics.narration_shown = (run.metrics.narration_shown or 0) + 1
            apart = bool(state.reply)
            phase = Phase.STEP
            closed, asked = state.consult_closed, state.refused[Kind.SEARCH_LIMIT]
            async with aclosing(self.dispatcher.run_tools(run, completion)) as events:
                async for event in events:
                    yield event
            # The main model has already chosen its action. Check a missing capability only when it
            # reached for a tool that the registry does not expose; ordinary turns pay no extra call.
            if state.refused[Kind.UNKNOWN_TOOL] == 1 and not writes(state.calls) and self.capability is not None:
                missing = await self.capability.refusal({"prompt": plan.request, "document": plan.document,
                                                         "history": plan.history})
                if missing is not None:
                    say = Say(Situation.MISSING_OPERATION, missing or UNKNOWN_TOOL_FACT)
                    async with aclosing(self._end(run, Outcome.STUCK, say)) as events:
                        async for event in events:
                            yield event
                    return
            if (closed and state.refused[Kind.SEARCH_LIMIT] > asked and not state.answer_now
                    and not edits(state.calls)):
                # Told the consultations are closed, it asked again: told on, it would ask until the loop stops it
                # (seen live: 19 refused searches, then a stop with nothing said). It answers now, without tools.
                state.answer_now = True
                state.messages.append({"role": "user", "content": ANSWER_NOW_NOTE})
                continue
            if not state.consult_closed and (state.refused[Kind.SEARCH_LIMIT] >= MAX_CONSULT_REFUSED
                                             or not state.can_consult()):
                # Told twice that it has consulted enough, the model would ask on until the step limit (seen live:
                # 11 refused searches, then "Mi fermo dopo 12 passaggi" and nothing written). With the slot full it
                # is told at once: the note is appended, so what the slot holds is read again only from here.
                state.consult_closed = True
                state.messages.append({"role": "user", "content": CONSULT_CLOSED_NOTE})
            if state.refused[Kind.UNKNOWN_TOOL] >= 2 and not writes(state.calls):
                say = Say(Situation.MISSING_OPERATION, UNKNOWN_TOOL_FACT)
                async with aclosing(self._end(run, Outcome.STUCK, say)) as events:
                    async for event in events:
                        yield event
                return
            if state.refused[Kind.REPEAT] >= MAX_REPEATS or state.looped >= MAX_REPEATS:
                async with aclosing(self._end(run, Outcome.STUCK, Say(Situation.STUCK))) as events:
                    async for event in events:
                        yield event
                return
            # Steps that only re-send what the document already says: the edit is finished, the model just
            # does not stop. Ending here is the work done, not an interruption.
            if state.idle >= MAX_IDLE_STEPS and writes(state.calls):
                ending = Say(Situation.EDITS_APPLIED, _applied(state))
                async with aclosing(self._end(run, Outcome.DONE_IDLE, ending, norms=True, fresh=True)) as events:
                    async for event in events:
                        yield event
                return
        ending = Say(Situation.STEP_LIMIT, _applied(state))
        async with aclosing(self._end(run, Outcome.STEP_LIMIT, ending)) as events:
            async for event in events:
                yield event

    def _prewarm(self, session_id: str) -> None:
        """The case's chunks embedded while the run plans and writes: its searches find them ready, or take bm25 at
        once while they are embedded (CaseProvider.warm). Its end is logged, never its text."""
        if not self.store.available:
            return
        started = time.monotonic()
        task = asyncio.create_task(asyncio.to_thread(CaseProvider(self.store, session_id).warm))
        self._prewarms.add(task)

        def done(task: asyncio.Task[tuple[str, int]]) -> None:
            self._prewarms.discard(task)
            if task.cancelled():
                return
            if (error := task.exception()) is not None:
                logging.getLogger(__name__).warning("case prewarm failed: %s", type(error).__name__)
                return
            outcome, chunks = task.result()
            logging.getLogger(__name__).info("case prewarm %s: %d chunks in %.1f s", outcome, chunks,
                                             time.monotonic() - started)

        task.add_done_callback(done)

    def _streams(self, run: Run) -> bool:
        """A chat reply is shown while it is written where no check depends on the whole work (rfc/040): no
        critique, no precedents, no change to the document in this run (the checks on a reply after one, such as
        the memo left in the chat, judge it whole), and not the answer asked for without tools (it may come back
        as a call written as text, see TOOL_MARKUP)."""
        return (self.settings.stream_reply and not run.plan.critique and not run.plan.precedents
                and not edits(run.state.calls) and not run.state.answer_now)

    def _show(self, run: Run, draft: Draft, reviewed: str, writing: bool = False) -> Iterator[dict[str, Any]]:
        """The part of `reviewed`, a checked prefix of the step's reply, that the lawyer does not have yet."""
        plan, state = run.plan, run.state
        piece = draft.take(reviewed)
        if piece is None:
            # Never expected (the notation is rewritten only inside a closed bracket): the sentences shown are not
            # shown again, the rest follows.
            logging.getLogger(__name__).warning("streamed reply diverged from its final text")
            draft.restart()
            piece = draft.take(reviewed) or ""
        if not piece:
            return
        state.reply.append(piece)
        if writing:
            run.metrics.streamed = (run.metrics.streamed or 0) + 1
        visible = piece
        if plan.source_links_version:
            try:
                visible = verified_source_links(piece, plan.source_ids, plan.source_units)
            except ValueError:
                logging.getLogger(__name__).warning("source links not rendered for a reply piece")
        yield protocol.text(visible)

    async def _end(self, run: Run, outcome: Outcome, say: Say | None = None, report: bool = True,
                   norms: bool = False, fresh: bool = False) -> AsyncIterator[dict[str, Any]]:
        """How a run ends: a last word from the voice, the server's own checks of the critique and the precedents,
        the norms card (prepared alongside a check, unless `fresh`), then done."""
        run.state.outcome = outcome
        if say is not None:
            # After the reply or an edit the word is a note; alone it is the reply, and must be said.
            said = bool(run.state.reply or writes(run.state.calls))
            async with aclosing(self.voice.speak(say, run.plan.request, "note" if said else "reply",
                                                 required=not said, metrics=run.metrics)) as events:
                async for event in events:
                    yield event
        if report:
            async with aclosing(self.phases.critique_report(run)) as events:
                async for event in events:
                    yield event
        if norms and (not run.plan.reading or router.legal_intent(run.plan.request)):
            try:
                async with aclosing(self._norms(run, fresh)) as events:
                    async for event in events:
                        yield event
            except Exception:  # the card is extra: the document is written, the run ends as done
                logging.getLogger(__name__).exception("norms card failed")
                run.metrics.norms = "failed"
        if run.state.evidence_audit:
            yield protocol.evidence(run.state.evidence_audit)
        yield protocol.DONE

    async def _norms(self, run: Run, fresh: bool) -> AsyncIterator[dict[str, Any]]:
        """The norms card: the one prepared alongside a check, or made now when `fresh` or none was prepared."""
        job, run.state.norms_job = run.state.norms_job, None
        if job is not None and not fresh:
            async with aclosing(pinging(job)) as beats:
                async for beat in beats:
                    yield beat
            for event in job.result():
                yield event
        else:
            if job is not None:
                job.cancel()
            async with aclosing(self.phases.explain(run, "".join(run.state.reply), run.state.calls)) as events:
                async for event in events:
                    yield event

    def _log(self, run: Run, started: float) -> None:
        # One line per run: enough to tell a slow model from a stuck app, never the content. RunMetrics.entry is
        # the whitelist: numbers, and names from fixed sets.
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="seconds"),
            "session": run.plan.session_id,
            "run": run.session.run_id,
            "outcome": run.state.outcome,
            "durationS": round(time.monotonic() - started, 2),
            **run.metrics.entry(run.state),
        }
        try:
            path = Path(self.settings.run_log)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry) + "\n")
        except OSError:
            logging.getLogger(__name__).warning("run log not writable: %s", self.settings.run_log)


# Stated the same way whether or not there are any, so no voice reads "4 modifiche" as four still to make.
APPLIED = "modifiche già applicate e conservate nel documento: "


def _applied(state: RunState) -> str:
    """What this run changed, as a fact: "...: 4 (pagine 1, 2)", or "...: nessuna"."""
    done = writes(state.calls)
    if not done:
        return APPLIED + "nessuna"
    pages = sorted({p for c in done if isinstance(p := c.args.get("page"), int)})
    where = f" (pagin{'a' if len(pages) == 1 else 'e'} {', '.join(map(str, pages))})" if pages else ""
    return f"{APPLIED}{len(done)}{where}"
