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
from ..kit.evidence import Origin
from ..kit.llm import TOOL_MARKUP, Completion, LlmClient, LlmError, ToolCall
from ..kit.rules import system_note
from ..legal import router, terms
from ..legal.library import Library
from ..protocol import MAX_PAGE_WORDS, Step
from ..tools import APP_FEATURES, EDITS_OPEN, EXPORT_TOOLS, MUTATING, capability_catalog, offered
from . import inline_notes
from .admission import CHARS_PER_TOKEN, DEGRADED, WRITE_ROOM_TOKENS, Admission, PreflightError, opening
from .capability import CapabilityGate
from .checks import edits, restoring, verbatim_note, writes, written_text
from .context import READ_SYSTEM_PROMPT, SYSTEM_PROMPT
from .critique import edit_claims, receipt
from .dispatch import Dispatcher, Superseded
from .edit_delivery import (
    corrects_open_document,
    delivery_gap,
    edit_instruction,
    explicit_examples,
    fill_examples,
    inspection_summary,
    literal_field_replacement,
    only_examples,
    requested_target,
    sample_inspection,
)
from .gates import Kind
from .hooks import FollowUp, amend, follow_up, probe
from .intents import (
    explicit_document_destination,
    export_only,
    names_export,
    proceeds,
    requested_export,
    requested_new_document,
)
from .orchestration import OrchestrationError, prepare_work
from .pair import Pair
from .pipeline import ANSWERED, Phases
from .progressive import Draft
from .receipts import findings_card, report
from .repair import replace_candidate, shown_note
from .retry import RETRY_NOTE, delivery_reminders, retry_verified, transient_failure, unsettled
from .runstate import Outcome, Phase, Plan, Run, RunMetrics, RunState, Session
from .scheduler import HEARTBEAT_S, TOOL_CALL_ERROR, Scheduler, drafting, is_flood, pinging
from .scope import IntentGate
from .series import labelled_arguments, labelled_order
from .situations import Say, Situation, preflight
from .source_transfer import (
    FIELDS_PENDING,
    READ_PENDING,
    fields_only_note,
    note_arguments,
    requested_fields,
    transfer_gap,
)
from .voice import Voice
from .web_search import unsupported_web_report, web_requested
from .workflow import read_only, verification_request

WARM_UP_TIMEOUT_S = 300.0
WARM_UP_POLL_S = 2
MAX_REPEATS = 3
MAX_RESAMPLES = 3
MAX_CONSULT_REFUSED = 2
# Refusals that send back no write: a search past its limit, a tool the app lacks, a write in a run that only reads.
NO_WRITE = frozenset({Kind.SEARCH_LIMIT, Kind.UNKNOWN_TOOL, Kind.READ_ONLY})
# The ends the server gives the work by its own checks, which the pair's retry or fallback runs again: never the model
# or the context failing, which a second run on the same request meets again.
RERUN = frozenset({Outcome.PARTIAL, Outcome.STUCK, Outcome.STEP_LIMIT})
CONSULT_CLOSED_NOTE = system_note("le consultazioni sono chiuse per questa richiesta: non chiamare più gli strumenti che "
                                  "cercano nelle fonti o negli allegati, verrebbero rifiutati. Svolgi ora la richiesta "
                                  "con i fatti, i passi e le fonti che hai già qui sopra.")
ANSWER_NOW_NOTE = system_note("non puoi più usare strumenti in questa richiesta: ogni chiamata verrebbe rifiutata. "
                              "Rispondi ora all'avvocato in chat con i fatti, i passi e le fonti che hai già qui "
                              "sopra, e di' chiaramente cosa non hai potuto verificare.")
MAX_IDLE_STEPS = 2
CREATE_PENDING = "L’app non ha confermato la creazione del documento."
CREATE_NOTE = ("Crea l’elaborato richiesto con create_document. Riporta nel corpo i dati necessari che trovi nella "
               "richiesta, nel documento aperto o negli allegati pertinenti. Per una nota ricavata da un originale, "
               "leggi prima il passaggio che contiene l’informazione richiesta. Usa segnaposto solo per i dati mancanti "
               "e conserva i nomi dei campi indicati. Distingui condizioni proposte da impegni già confermati. "
               "Richiama norme solo quando servono alla consegna. Attendi la conferma dell’app.")
FLOOD_NOTE = system_note("stavi ripetendo la stessa chiamata molte volte di seguito, quindi non è stato modificato "
                         "nulla. Fai UNA sola chiamata per messaggio: per inserire più dati nello stesso paragrafo usa "
                         "un solo update_block con il testo completo del paragrafo.")
_TRUNCATED = re.compile(r"unexpected end of input|column (?:[6-9]\d{3}|\d{5,})")
SPLIT_NOTE = system_note("la chiamata era troppo lunga ed è stata troncata, quindi non è stato creato nulla. Rifalla "
                         "in più passaggi, UNA chiamata per messaggio: ora create_document con la sola prima pagina, "
                         f"al massimo {MAX_PAGE_WORDS} parole; poi, dopo il risultato, add_page per ciascuna delle "
                         f"altre pagine, una alla volta, ognuna al massimo {MAX_PAGE_WORDS} parole. Contenuto "
                         "completo, nessuna pagina persa.")
UNKNOWN_TOOL_FACT = "il lavoro richiede uno strumento che l'app non ha"
SHOWN_FACT = "la parte della risposta già mostrata è verificata e resta; il seguito non viene mostrato"
UNEDITED_NOTE = system_note("dopo l'ultima verifica nessuna modifica è stata applicata al documento, ma la risposta dice "
                            "di averlo modificato. Applica ora con gli strumenti la correzione indicata dalla verifica; "
                            "se non va fatta, di' in una frase perché, riportando tra virgolette il testo del documento "
                            "che lo mostra, senza dire di averla fatta.")
UNEDITED = "La correzione indicata dall'ultima verifica non risulta applicata; le modifiche precedenti restano nel documento."


class RunManager:
    def __init__(self, settings: Settings, llm: LlmClient, library: Library, store: Store,
                 today: Callable[[], str] = terms.today, *, intent_scheduler: Scheduler | None = None,
                 partner: Scheduler | None = None) -> None:
        self.settings = settings
        self.llm = llm
        self.library = library
        self.store = store
        from ..kit.ingestion import IngestionQueue
        self.ingestion = IngestionQueue()
        self._sessions: dict[str, Session] = {}
        self._prewarms: set[asyncio.Task[tuple[str, int]]] = set()
        # The scanned pages an OCR deadline left, read in the background, one task per (session, document).
        self._ocr: dict[tuple[str, str], asyncio.Task[None]] = {}
        self.scheduler = Scheduler(settings, llm)
        self.admission = Admission(settings, llm, library, store, today)
        self.voice = Voice(self.scheduler, settings)
        # The pair's second model (PAIR_ROLES): `partner` on its own server, or the first model reading its own work
        # twice when the partner's address is the first model's.
        self.pair = Pair(partner or self.scheduler, self.scheduler, settings.pair_roles) if settings.pair_roles else None
        self.phases = Phases(self.scheduler, self.admission, library, store, voice=self.voice, pair=self.pair)
        self.dispatcher = Dispatcher(settings, library, store)
        self.capability: CapabilityGate | None = None
        self.intent = IntentGate(intent_scheduler or self.scheduler,
                                 capability_catalog(settings) + "\n" + self.dispatcher.web.description,
                                 plan_cloud=settings.planner_provider != "local",
                                 full_web=self.dispatcher.web.mode == "brave" and bool(settings.brave_search_api_key))

    def status(self) -> dict[str, int]:
        return self.scheduler.status()

    def _writer(self, run: Run) -> Scheduler:
        """The model that writes this run: the first one, or the partner in a run it makes again (pair fallback)."""
        return self.pair.sides(run.state.rerun)[0] if self.pair is not None else self.scheduler

    async def health(self) -> dict[str, Any]:
        legal = await asyncio.to_thread(self.library.stats) if self.library.available else {}
        return {"ok": await self.llm.healthy(), **self.status(), "legalSources": self.library.available,
                "legalBuiltAt": legal.get("built_at"), "languageBias": len(self.llm.language_bias),
                "intentGate": self.settings.intent_gate_mode, "webSearch": self.dispatcher.web.mode,
                "plannerProvider": self.settings.planner_provider,
                "documentReviewConfigured": bool(self.settings.grammar_url),
                "intentModel": self.settings.capability_model or self.settings.model,
                "intentIsolated": self.intent.scheduler is not self.scheduler,
                "readingWorkflow": self.settings.reading_workflow,
                "retrievalMode": retrieval_env(RETRIEVAL_MODE), "caseRetrievalMode": retrieval_env(CASE_RETRIEVAL_MODE)}

    async def warm_up(self, timeout_s: float = WARM_UP_TIMEOUT_S) -> bool:
        """Warm the first admission prefix once; never saturate all slots ahead of live requests."""
        intent = self.settings.intent_gate_mode != "off" and not self.settings.intake_prefix
        scheduler = self.intent.scheduler if intent else self.scheduler
        prompt = self.intent.system if intent else READ_SYSTEM_PROMPT if self.settings.reading_workflow else SYSTEM_PROMPT
        # The prefix of an app with every feature: once released, every run's.
        tools = [] if intent else offered(self.settings.reading_workflow, self.settings, frozenset(APP_FEATURES))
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
        public_goals = ()
        edit_target = ""
        holder = request.get("_planner_holder", request.get("_holder", ""))
        selection = request.get("plannerSelection")
        prompt = str(request.get("prompt") or "")
        table_args = None
        if (self.settings.table_fill and request.get("document") and self.store.available
                and (order := labelled_order(prompt))):
            try:
                name, tables = await asyncio.to_thread(self.store.tables, request["sessionId"], order["file"])
                if name.casefold() == order["file"].casefold():
                    table_args = labelled_arguments(order, request["document"], tables)
            except LookupError:
                pass
        fill_open = bool(request.get("document") and only_examples(prompt))
        known_edit = request.get("document") and (fill_open or table_args or inline_notes.whole_command(prompt)
                    or literal_field_replacement(prompt, request["document"]) is not None)
        if known_edit and self.settings.intent_gate_mode != "off":
            public_goals, edit_target = ("revise",), "edit"
        elif self.settings.intent_gate_mode != "off":
            pages, total = await asyncio.to_thread(self.store.page_samples, request["sessionId"]) \
                if self.store.available else ([], 0)
            started = time.monotonic()
            intent_metrics = RunMetrics()
            shared = opening(self.settings, request, stored_material=bool(total)) if (self.settings.intake_prefix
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
                            trimmed=[], admission=decision.say, planner_holder=holder, planner_selection=selection, request=str(request.get("prompt") or ""),
                            preflight_metrics=preflight, preflight_calls=calls)
            resolution = decision.resolution
            public_goals = decision.public_goals
            edit_target = decision.edit_target
            preflight["resolved"] = int(resolution is not None)
            preflight["resolvedTurns"] = len(resolution.recalled) if resolution else 0
        started = time.monotonic()
        plan = await self.admission.prepare(request, resolution)
        preflight["admissionMs"] = round((time.monotonic() - started) * 1000)
        go_ahead = proceeds(str(request.get("prompt") or ""), list(request.get("history") or []))
        preflight["proceedRule"] = int(go_ahead)
        writable = not plan.reading and not read_only(plan.request)
        replacement = literal_field_replacement(plan.request, plan.document) if writable else None
        in_place = writable and corrects_open_document(plan.request, plan.document)
        editor_order = writable and explicit_document_destination(plan.request)
        # An export the request orders, in a format the app writes, is the server's to carry out: at once for an order
        # only to export the open document, after the work for one that orders work first.
        export_format = requested_export(plan.request)
        export_format = export_format if export_format == "pdf" or export_format in plan.export_formats else None
        export = export_format if plan.document is not None and export_only(plan.request) else None
        new_document = writable and not fill_open and not in_place and replacement is None and table_args is None and (
            plan.document is None if editor_order else requested_new_document(
                plan.request, public_goals, edit_target, plan.document is not None,
                cloud_planning=self.settings.planner_provider != "local"))
        if export:
            new_document, edit_target, public_goals = False, "", ("export",)
        elif fill_open and writable:
            edit_target = "fill_examples"
            if public_goals:
                public_goals = ("revise",)
        elif replacement or in_place or (table_args and writable):
            edit_target = "edit"
            if public_goals:
                public_goals = ("revise",)
        elif new_document:
            edit_target = ""
            if public_goals:
                public_goals = tuple(dict.fromkeys(["draft", *(g for g in public_goals if g not in {"answer", "clarify"})]))
        elif plan.document is not None and writable:
            edit_target = "edit" if editor_order else requested_target(plan.request, edit_target, public_goals)
            if editor_order and public_goals:
                public_goals = tuple(dict.fromkeys(["revise", *(g for g in public_goals if g not in {"draft", "answer", "clarify"})]))
        else:
            edit_target = ""
        if public_goals and read_only(plan.request):
            passive = tuple(g for g in public_goals if g not in {"draft", "revise", "organize", "export"})
            public_goals = (tuple(dict.fromkeys(("compare", *passive))) if verification_request(plan.request)
                            else passive or ("answer",))
        if "export" in public_goals and len(public_goals) > 1 and not names_export(plan.request):
            # An export the delivery would require of a request that never speaks of one (parere_stato_revisione).
            public_goals = tuple(g for g in public_goals if g != "export")
        preflight["editDelivery"] = int(bool(edit_target))
        fields = requested_fields(plan.request, plan.document) if new_document else ()
        return replace(plan, preflight_metrics=preflight, preflight_calls=calls, proceeds=go_ahead,
                       planner_holder=holder, public_goals=public_goals,
                       planner_selection=selection, secondary_open=request.get("secondaryEditor") is True,
                       edit_target=edit_target, new_document=new_document, field_replacement=replacement,
                       source_fields=fields, fields_only_note=fields_only_note(plan.request, fields),
                       table_arguments=table_args if writable else None, export_format=export_format or "",
                       export_only=bool(export))

    def _case_files(self) -> Store:
        if not self.store.available:
            raise AttachmentError("archivio degli allegati non disponibile su questo server")
        return self.store

    async def add_attachment(self, session_id: str, name: str, mime: str, data: bytes,
                             added: float | None = None) -> dict[str, Any]:
        """One file into the conversation's case file (the upload endpoint and `ingest`)."""
        card = await self.ingestion.run(self._case_files().add, session_id, name, mime, data, added)
        await self.continue_ocr(session_id)
        return card

    async def begin_upload(self, session_id: str, name: str, mime: str, size: int) -> dict[str, Any]:
        return await asyncio.to_thread(self._case_files().begin_upload, session_id, name, mime, size)

    async def upload_chunk(self, session_id: str, upload: str, offset: int, data: bytes) -> int:
        return await asyncio.to_thread(self._case_files().upload_chunk, session_id, upload, offset, data)

    async def finish_upload(self, session_id: str, upload: str) -> dict[str, Any]:
        """A file sent in chunks into the case file, read in its turn with every other upload."""
        card = await self.ingestion.run(self._case_files().finish_upload, session_id, upload)
        await self.continue_ocr(session_id)
        return card

    async def continue_ocr(self, session_id: str) -> None:
        """Starts the background OCR of every document of the case file a deadline left part-read and no task reads
        yet: after an upload, and at a run, so a restart of the server only delays it."""
        for sha in await asyncio.to_thread(self._case_files().pending_ocr, session_id):
            key = (session_id, sha)
            if key not in self._ocr:
                self._ocr[key] = asyncio.create_task(self._read_left(session_id, sha))

    async def _read_left(self, session_id: str, sha: str) -> None:
        """One batch at a time through the reading queue, so the uploads in between wait one batch at most."""
        try:
            while await self.ingestion.run(self._case_files().continue_ocr, session_id, sha):
                pass
        except Exception:  # the pages stay unread, and the next upload or run starts again
            logging.getLogger(__name__).exception("background OCR stopped")
        finally:
            self._ocr.pop((session_id, sha), None)

    def close(self) -> None:
        """Stops the background OCR and the reading queue."""
        for task in self._ocr.values():
            task.cancel()
        self.ingestion.close()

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
        decoded. Read in parallel, numbered in the order attached: doc. 1 is the first file the user picked."""
        decoded = []
        rejected = []
        for a in attachments:
            try:
                data = await asyncio.to_thread(protocol.decode_file, a.get("data") or "")
            except ValueError:
                rejected.append(a["name"])
                continue
            if data:
                decoded.append((a, data))
        places = await asyncio.to_thread(self.store.reserve, session_id, len(decoded))
        jobs = {asyncio.create_task(self.add_attachment(session_id, a["name"], a.get("mimeType", ""), data, place)):
                a["name"] for (a, data), place in zip(decoded, places, strict=True)}
        return jobs, rejected

    async def ingest(self, session_id: str, attachments: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
        """Reads the files a run brought, all at once, with progress for the app; then the run starts."""
        await self.continue_ocr(session_id)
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
                    except Exception as e:  # noqa: BLE001
                        problems.append(f"{jobs[task]}: {e}")
                if pending:
                    yield protocol.status(Step.ATTACHMENTS, f"Letti {done_count} allegati su {len(jobs)}")
        finally:
            for task in pending:
                task.cancel()
        label = f"Allegati letti: {done_count} file, {pages} pagine" + (f" ({ocr} con OCR)" if ocr else "")
        yield protocol.status(Step.ATTACHMENTS, label, "; ".join(problems))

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
        session = Session(uuid.uuid4().hex[:12])
        self._sessions[plan.session_id] = session
        metrics = RunMetrics(trimmed=list(plan.trimmed), degraded=list(plan.degraded),
                             source_conflicts=plan.source_conflicts, preflight=dict(plan.preflight_metrics),
                             calls=list(plan.preflight_calls))
        run = Run(plan, RunState(messages=[]) if plan.admission else RunState.start(plan), metrics, session)
        if plan.doc_names:
            run.state.case_file = CaseFile(self.store.pages, plan.session_id, plan.precedents)
        started = time.monotonic()
        if plan.doc_names and self.settings.case_prewarm:
            self._prewarm(plan.session_id)
        self.scheduler.run_started()
        hybrid = self.settings.planner_provider != "local" and plan.planner_holder is not None
        try:
            async with aclosing(self._events(run, hybrid)) as events:
                async for event in events:
                    if self._sessions.get(plan.session_id) is not session:
                        raise Superseded()
                    if event.get("type") == "text" and run.metrics.first_text_s is None:
                        run.metrics.first_text_s = round(time.monotonic() - started, 2)
                    yield event
        except Superseded:
            run.state.outcome = Outcome.SUPERSEDED
        finally:
            if run.state.norms_job is not None:
                run.state.norms_job.cancel()
            self.scheduler.run_ended()
            session.release()
            if self._sessions.get(plan.session_id) is session:
                del self._sessions[plan.session_id]
            self._log(run, started)

    async def _events(self, run: Run, hybrid: bool) -> AsyncIterator[dict[str, Any]]:
        seen = {"error": False, "card": False}
        async with aclosing(self._shown(run, hybrid, seen)) as events:
            async for event in events:
                yield event
        if hybrid and self.pair is not None and self.pair.reruns and run.state.outcome in RERUN:
            async with aclosing(self._again(run, seen)) as events:
                async for event in events:
                    yield event
        if hybrid:
            card = findings_card(run)
            if card:
                seen["card"] = True
                yield card
            # A request turned away is answered with its reason, as the voice answers it without the planner.
            failed = seen["error"] or run.state.outcome not in {Outcome.DONE, Outcome.ANALYSIS, Outcome.DONE_IDLE,
                                                                 Outcome.ADMISSION}
            async with aclosing(report(run, self.settings, failed, seen["card"])) as events:
                async for event in events:
                    yield event

    async def _shown(self, run: Run, hybrid: bool, seen: dict[str, bool]) -> AsyncIterator[dict[str, Any]]:
        """The work's events as the app gets them. Under the planner the local model's text is held back and the
        work's own end left to the report: `seen` notes an error end, and a card only the lawyer sees."""
        async with aclosing(self._work(run, hybrid)) as events:
            async for event in events:
                kind = event["type"]
                if hybrid and kind == "planner_cover":
                    if not run.state.rerun:
                        yield protocol.text(event["text"] + "\n\n")
                    continue
                if hybrid and kind in {"done", "error"}:
                    seen["error"] = kind == "error"
                    break
                if hybrid and kind == "text":
                    continue
                seen["card"] |= kind == "ui"
                yield event

    async def _again(self, run: Run, seen: dict[str, bool]) -> AsyncIterator[dict[str, Any]]:
        """A run the server saw fail by itself, run again from the start, once (pair retry, fallback). Only under the
        planner, where nothing the first run wrote reached the lawyer but its calls; the app's document is put back
        as the run found it first, and only by calls that put it back exactly: never after a write whose effect is
        not known (rfc/073), which no call can be sure to undo."""
        restore = (None if run.state.rerun or any(unsettled(c) for c in run.state.calls)
                   else restoring(run.plan.document, run.state.calls))
        counts = run.metrics.pair or {}
        if restore is None:
            run.metrics.pair = {**counts, "rerunSkipped": counts.get("rerunSkipped", 0) + 1}
            return
        yield protocol.status(Step.RETRY, "Rifaccio il lavoro da capo",
                              "Il primo tentativo non è riuscito: riporto il documento com'era e riprovo.")
        for name, args in restore:
            result: dict[str, Any] = {}
            async with aclosing(self.dispatcher.send(run.session, name, args, result)) as events:
                async for event in events:
                    yield event
            if not result.get("ok"):
                logging.getLogger(__name__).warning("rerun: %s did not put the document back", name)
                run.metrics.pair = {**counts, "rerunSkipped": counts.get("rerunSkipped", 0) + 1}
                return
        if run.state.norms_job is not None:
            run.state.norms_job.cancel()
        run.state = RunState.start(run.plan)
        run.state.rerun = True
        if run.plan.doc_names:
            run.state.case_file = CaseFile(self.store.pages, run.plan.session_id, run.plan.precedents)
        run.metrics.pair = {**counts, "rerun": counts.get("rerun", 0) + 1}
        seen["error"] = False
        async with aclosing(self._shown(run, True, seen)) as events:
            async for event in events:
                yield event

    async def _work(self, run: Run, hybrid: bool) -> AsyncIterator[dict[str, Any]]:
        plan = run.plan
        if plan.admission:
            run.state.outcome = Outcome.ADMISSION
            if not hybrid:
                async with aclosing(self.voice.answer(plan.admission, plan.request)) as events:
                    async for event in events:
                        yield event
            return
        try:
            async with aclosing(self._run(run)) as events:
                async for event in events:
                    yield event
        except OrchestrationError as e:
            run.state.outcome = Outcome.MODEL_ERROR
            yield protocol.error(str(e))
        except PreflightError as e:
            run.state.outcome = Outcome.MODEL_ERROR if e.status == 503 else Outcome.CONTEXT_FULL
            if hybrid:
                return
            async with aclosing(self.voice.speak(preflight(e.status), plan.request, "error",
                                                 metrics=run.metrics)) as events:
                async for event in events:
                    yield event
        except (LlmError, OSError) as e:
            run.state.outcome = Outcome.MODEL_ERROR
            logging.getLogger(__name__).warning("agent generation failed (%s)", type(e).__name__)
            say = Say(Situation.MODEL_ERROR, _applied(run.state))
            if hybrid:
                return
            async with aclosing(self.voice.speak(say, plan.request, "error", metrics=run.metrics)) as events:
                async for event in events:
                    yield event

    async def _run(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        plan, state, phases = run.plan, run.state, self.phases
        hybrid = self.settings.planner_provider != "local" and plan.planner_holder is not None
        inspection = (inspection_summary(plan.document) if plan.document is not None
                      and verification_request(plan.request) else "")
        if inspection:
            state.put_in_request(inspection + " Verifica sul testo attuale le affermazioni dei turni precedenti. "
                                 "Descrivi i riscontri in chat con brevi citazioni dal documento. "
                                 "Distingui ciò che puoi confermare da ciò che resta aperto.",
                                 state.messages[-1]["content"])
        sample_check = sample_inspection(plan.document, plan.history) if inspection else ""
        if inspection:
            yield protocol.text(inspection + "\n\n")
        if hybrid:
            try:
                async with aclosing(prepare_work(run, self._writer(run), self.settings, phases)) as events:
                    async for event in events:
                        yield event
            except OrchestrationError:
                if not sample_check:
                    raise
                run.state.outcome = Outcome.PARTIAL
                state.reply.append(sample_check)
                yield protocol.text(sample_check + " Il piano cloud non è disponibile per ulteriori verifiche.")
                yield protocol.DONE
                return
        if sample_check:
            state.reply.append(sample_check)
            yield protocol.text(sample_check)
            async with aclosing(self._end(run, Outcome.DONE, report=False)) as events:
                async for event in events:
                    yield event
            return
        if plan.fields_only_note:
            args = note_arguments(plan.source_fields)
            if args is None:
                state.outcome = Outcome.STUCK
                state.clarification_requested = True
                missing = [f"{f.kind} ({f.subject})" for f in plan.source_fields if f.value is None]
                reason = "Indica il valore da usare per " + ", ".join(missing) + ". La fonte non lo determina in modo univoco."
                yield protocol.clarification("Prima di creare la nota", reason)
                yield protocol.error(reason)
                return
            call = ToolCall(f"call_{uuid.uuid4().hex}", "create_document", json.dumps(args, ensure_ascii=False))
            async with aclosing(self.dispatcher.run_tools(run, Completion(tool_calls=[call]))) as events:
                async for event in events:
                    yield event
            if edits(state.calls):
                async with aclosing(self.dispatcher.readback(run)) as events:
                    async for event in events:
                        yield event
            async with aclosing(self._end(run, Outcome.DONE, report=False)) as events:
                async for event in events:
                    yield event
            return
        if plan.table_arguments:
            call = ToolCall(f"call_{uuid.uuid4().hex}", "compila_da_tabella", json.dumps(plan.table_arguments))
            async with aclosing(self.dispatcher.run_tools(run, Completion(tool_calls=[call]))) as events:
                async for event in events:
                    yield event
            counts = state.table_fill
            if not counts or not counts["pages"] or counts["skipped"] or counts["pages"] != counts["rows"]:
                state.outcome = Outcome.PARTIAL if edits(state.calls) else Outcome.STUCK
                yield protocol.error("L’editor non ha confermato la compilazione di tutte le righe.")
                return
            message = f"L’editor ha confermato {counts['pages']} pagine compilate dalla tabella."
            state.reply.append(message)
            yield protocol.text(message)
            async with aclosing(self._end(run, Outcome.DONE)) as events:
                async for event in events:
                    yield event
            return
        if not plan.reading and not read_only(plan.request) and not plan.new_document:
            problem = inline_notes.scope_problem(plan.request, plan.app, plan.secondary_open)
            if problem:
                state.outcome = Outcome.STUCK
                yield protocol.status(Step.SELF_CHECK, problem)
                yield protocol.ui(protocol.Component.MATRIX, {"title": "Formattazione sospesa", "pages": [],
                    "sections": [{"title": "Documento da aprire", "items": [problem]}]})
                yield protocol.error(problem)
                return
            annotations = inline_notes.replacements(plan.request, plan.document, plan.secondary_open)
            if annotations is not None:
                if not annotations:
                    state.outcome = Outcome.STUCK
                    reason = "Non ho trovato appunti tra parentesi nel documento aperto."
                    yield protocol.status(Step.SELF_CHECK, reason)
                    yield protocol.error(reason)
                    return
                for args in annotations:
                    call = ToolCall(f"call_{uuid.uuid4().hex}", "replace_text", json.dumps(args, ensure_ascii=False))
                    before = len(state.calls)
                    async with aclosing(self.dispatcher.run_tools(run, Completion(tool_calls=[call]))) as events:
                        async for event in events:
                            yield event
                    if not any(c.ok and c.name == "replace_text" and c.args == args for c in state.calls[before:]):
                        state.outcome = Outcome.PARTIAL if edits(state.calls) else Outcome.STUCK
                        yield protocol.error("L’editor non ha confermato tutte le annotazioni.")
                        return
                async with aclosing(self._end(run, Outcome.DONE, Say(Situation.EDITS_APPLIED, _applied(state)))) as events:
                    async for event in events:
                        yield event
                return
            if plan.document is not None and (marks := inline_notes.instruction(plan.request, plan.app)):
                state.put_in_request(marks, state.messages[-1]["content"])
        if plan.new_document:
            requirements = "\n".join(field.instruction() for field in plan.source_fields)
            state.put_in_request("\n".join(filter(None, (CREATE_NOTE, requirements))), state.messages[-1]["content"])
        if plan.edit_target:
            state.put_in_request(edit_instruction(plan.edit_target), state.messages[-1]["content"])
        if (plan.new_document or plan.edit_target) and (
                given := verbatim_note(plan.asked_request)):
            state.put_in_request(given, state.messages[-1]["content"])
        if plan.degraded:
            yield protocol.status(Step.DEGRADED, "Non riesco a usare tutto il materiale",
                                  "; ".join(DEGRADED[key] for key in plan.degraded))
        if plan.trimmed:
            yield protocol.status(Step.CONTEXT_TRIMMED, "Ho ridotto il contesto più vecchio per farlo entrare")
        if not hybrid and self.settings.legal_query_planning:
            async with aclosing(phases.retrieve_law(run)) as events:
                async for event in events:
                    yield event
        if plan.doc_names:
            async with aclosing(phases.quote_attachment(run)) as events:
                async for event in events:
                    if event["type"] == "error":
                        state.outcome = Outcome.STUCK
                        yield event
                        return
                    if event is ANSWERED:
                        async with aclosing(self._end(run, Outcome.DONE, report=False)) as ending:
                            async for item in ending:
                                yield item
                        return
                    yield event
        if plan.analysis and not (plan.edit_target or plan.new_document) and (
            not hybrid or set(plan.public_goals) <= {"summarize", "compare", "answer", "research"}
        ):
            answered = False
            async with aclosing(phases.analyse(run, narrate=not hybrid)) as events:
                async for event in events:
                    if event is ANSWERED:
                        answered = True
                    else:
                        yield event
            if answered:
                state.outcome = Outcome.ANALYSIS
                yield protocol.DONE
                return
        if not hybrid and plan.precedents:
            async with aclosing(phases.matrix(run)) as events:
                async for event in events:
                    yield event
        if not hybrid and plan.critique:
            async with aclosing(phases.checklist(run)) as events:
                async for event in events:
                    yield event
        room = self.admission.limit - await self.admission.count(state.messages, state.app) - WRITE_ROOM_TOKENS
        state.consult_room = max(0, room) * CHARS_PER_TOKEN
        if not state.can_consult():
            state.consult_closed = True
            state.put_in_request(CONSULT_CLOSED_NOTE, state.messages[-1]["content"])
        if replacement := plan.field_replacement:
            for attempt in range(2):
                call = ToolCall(f"call_{uuid.uuid4().hex}", "replace_text", json.dumps(replacement, ensure_ascii=False))
                async with aclosing(self.dispatcher.run_tools(run, Completion(tool_calls=[call]))) as events:
                    async for event in events:
                        yield event
                if attempt or not state.calls or not transient_failure(state.calls[0]):
                    break
                if len(state.calls) == 1:  # a write the app did not answer was read back when it was settled
                    async with aclosing(self.dispatcher.readback(run)) as events:
                        async for event in events:
                            yield event
                if not retry_verified(plan.document, state.calls, call.name, replacement):
                    break
            if edits(state.calls):
                async with aclosing(self.dispatcher.readback(run)) as events:
                    async for event in events:
                        yield event
            gap = delivery_gap("literal", plan.document, state.calls)
            if gap:
                state.outcome = Outcome.STUCK
                yield protocol.error(gap)
                return
            reply = "L’app ha confermato la sostituzione richiesta nel documento."
            state.reply.append(reply)
            yield protocol.text(reply)
            async with aclosing(self._end(run, Outcome.DONE)) as events:
                async for event in events:
                    yield event
            return
        if plan.export_only:
            # A gate that refuses the export (a language issue to clear first) leaves the work to the model, with the
            # refusal in front of it; an export the app answered ends the run either way.
            async with aclosing(self._export(run)) as events:
                async for event in events:
                    yield event
            if state.calls and not any(c.ok for c in state.calls):
                state.outcome = Outcome.STUCK
                yield protocol.error("L’app non ha confermato l’esportazione del documento.")
                return
            if state.calls:
                reply = f"L’app ha confermato l’esportazione del documento in formato {plan.export_format}."
                state.reply.append(reply)
                yield protocol.text(reply)
                async with aclosing(self._end(run, Outcome.DONE)) as events:
                    async for event in events:
                        yield event
                return
        example_steps = 0
        if plan.edit_target == "fill_examples" and explicit_examples(plan.request):
            async with aclosing(fill_examples(run, self._writer(run), self.dispatcher, self.settings.max_steps)) as events:
                async for event in events:
                    yield event
            if any(not c.ok for c in state.calls):
                state.outcome = Outcome.PARTIAL if edits(state.calls) else Outcome.STUCK
                yield protocol.error("Compilazione interrotta. L’app non ha confermato tutte le sostituzioni.")
                return
            example_steps = len(state.calls)
            if edits(state.calls):
                async with aclosing(self.dispatcher.readback(run)) as events:
                    async for event in events:
                        yield event
            if only_examples(plan.request):
                gap = delivery_gap(plan.edit_target, plan.document, state.calls)
                if gap:
                    state.outcome = Outcome.PARTIAL if edits(state.calls) else Outcome.STUCK
                    yield protocol.error(gap)
                    return
                reply = f"Campi compilati con dati di esempio nel documento: {len(edits(state.calls))}."
                state.reply.append(reply)
                yield protocol.text(reply)
                async with aclosing(self._end(run, Outcome.DONE)) as events:
                    async for event in events:
                        yield event
                return
        # Once preparation has run, a standalone draft has no open source document to consult.
        create_first = (plan.new_document and plan.document is None and not plan.doc_names and not plan.passages
                        and not plan.precedents and not plan.critique and not router.legal_intent(plan.request)
                        and not set(plan.public_goals).intersection({"research", "compare", "calculate"}))
        apart = False
        phase = Phase.STEP
        # Checkpoints may spend a second bounded window while real work is still advancing.
        window = self.settings.max_steps
        progressed_at = 0
        known_evidence = {item.source_id for item in state.consulted}
        initial_pages = len((plan.document or {}).get("pages") or [])
        revised_pages: set[int] = set()
        retrying = False
        for step in range(1, 2 * window + initial_pages + 1):
            if step > 2 * window + len(revised_pages):
                break
            if step > window and step - progressed_at > 2 and not state.answer_now:
                break
            run.metrics.steps = step
            output = self.settings.max_output_tokens
            if step > 1 or hybrid:
                try:
                    output = await self.admission.fit(state.messages, plan.sources, plan.passages, state.matrix_note,
                                                      plan.history, app=state.app)
                except PreflightError:
                    if not writes(state.calls):
                        raise
                    say = Say(Situation.CONTEXT_FULL, _applied(state))
                    async with aclosing(self._end(run, Outcome.PARTIAL, say)) as events:
                        async for event in events:
                            yield event
                    return
            completion = Completion()
            last_heartbeat = time.monotonic()
            draft = Draft(plan.doc_names, plan.source_ids, self._streams(run), "".join(state.reply), apart)
            required: frozenset[str] = frozenset()
            if (plan.new_document and (create_first or state.repair_attempts["edit_delivery"])
                    and not any(c.ok and c.name == "create_document" for c in state.calls)):
                required = frozenset({"create_document"})
            elif (plan.edit_target and phase == Phase.REPAIR and state.repair_attempts["edit_delivery"]
                    and not state.reading and not edits(state.calls)):
                # The one delivery repair asked for the edit itself: a second prose answer cannot deliver it.
                required = EDITS_OPEN
            writer = self.pair.writer(phase, retrying, state.rerun) if self.pair is not None else self.scheduler
            try:
                async with aclosing(writer.generate(state.messages, state, run.metrics, output,
                                                    phase=Phase.PAGE if state.split else phase,
                                                    key=plan.session_id, required=required)) as events:
                    async for event in events:
                        if isinstance(event, Completion):
                            completion = event
                        elif event.get("type") != "text":
                            if event.get("kind") == Step.TOOL_PREP:
                                draft.stop()
                            yield event
                        else:
                            draft.add(event["text"])
                            if (judged := draft.ready()) is not None:
                                try:
                                    found = await probe(phases, run, draft.whole(judged))
                                except Exception:
                                    logging.getLogger(__name__).exception("reply probe failed: shown whole at the end")
                                    draft.stop()
                                    found = None
                                if found is not None:
                                    run.metrics.held = [*(run.metrics.held or []), found]
                                    draft.stop()
                                elif draft.live:
                                    if unsupported_web_report(plan.request, draft.whole(judged), state.web_searched, state.web_urls):
                                        draft.stop()
                                        continue
                                    for shown in self._show(run, draft, judged, writing=True):
                                        last_heartbeat = time.monotonic()
                                        yield shown
                            if not draft.live and (line := drafting(draft.raw, state)) is not None:
                                last_heartbeat = time.monotonic()
                                yield line
                            if time.monotonic() - last_heartbeat >= HEARTBEAT_S:
                                last_heartbeat = time.monotonic()
                                yield protocol.PING
            except LlmError as e:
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
                    say = Say(Situation.LAST_EDIT_FAILED, _applied(state))
                    async with aclosing(self._end(run, Outcome.PARTIAL, say, report=False)) as events:
                        async for event in events:
                            yield event
                    return
                state.resampled += 1
                notes = [shown_note("".join(state.reply))] if draft.shown else []
                status = protocol.status(Step.RETRY, "Riprovo")
                if is_flood(e):
                    notes.append(FLOOD_NOTE)
                elif truncated:
                    state.split = True
                    notes.append(SPLIT_NOTE)
                    status = protocol.status(Step.SPLIT, "Divido il documento in più passaggi")
                if notes:
                    state.messages.append({"role": "user", "content": "\n\n".join(notes)})
                yield status
                retrying = True
                continue
            retrying = False
            if writer is not self.scheduler:
                run.metrics.pair = {**(run.metrics.pair or {}), "steps": (run.metrics.pair or {}).get("steps", 0) + 1}
            if not completion.tool_calls:
                if state.answer_now and TOOL_MARKUP in completion.text:
                    async with aclosing(self._end(run, Outcome.STUCK, Say(Situation.STUCK))) as events:
                        async for event in events:
                            yield event
                    return
                gap = delivery_gap(plan.edit_target, plan.document, state.calls) if plan.edit_target else ""
                if example_steps and not gap and not edits(state.calls[example_steps:]):
                    gap = "Compilati i campi di esempio. Le altre modifiche richieste restano da verificare."
                creation_pending = plan.new_document and not any(c.ok and c.name == "create_document" for c in state.calls)
                if creation_pending:
                    gap = CREATE_PENDING
                elif plan.source_fields:
                    gap = transfer_gap(plan.source_fields, state.calls)
                if gap:
                    spent = state.repair_attempts["edit_delivery"] >= delivery_reminders(
                        state.calls, sent_back=any(n for kind, n in state.refused.items() if kind not in NO_WRITE))
                    if gap == READ_PENDING or spent or state.answer_now or any(
                            not c.ok and c.name in MUTATING and not transient_failure(c) for c in state.calls):
                        state.outcome = Outcome.PARTIAL if edits(state.calls) else Outcome.STUCK
                        yield protocol.error(FIELDS_PENDING if plan.source_fields and not creation_pending else gap)
                        return
                    state.repair_attempts["edit_delivery"] += 1
                    instruction = (CREATE_NOTE if creation_pending else "Correggi la bozza già creata nell’editor."
                                   if plan.source_fields else edit_instruction(plan.edit_target))
                    if state.calls and transient_failure(state.calls[-1]):
                        # The reminder only asks for an edit: the readback the retry needs is the server's own.
                        async with aclosing(self.dispatcher.readback(run)) as events:
                            async for event in events:
                                yield event
                        if retry_verified(plan.document, state.calls, state.calls[-2].name, state.calls[-2].args):
                            instruction = RETRY_NOTE + instruction
                    replace_candidate(state.messages, plan, completion.text, gap + " " + instruction)
                    yield protocol.status(Step.SELF_CHECK, "Verifico le modifiche nel documento")
                    phase = Phase.REPAIR
                    continue
                completion.text = draft.review(completion.text)
                again: FollowUp | None = None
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
                            say = Say(Situation.UNVERIFIED_REFERENCES, SHOWN_FACT)
                            async with aclosing(self._end(run, Outcome.PARTIAL, say, report=False)) as events:
                                async for event in events:
                                    yield event
                            return
                        state.outcome = Outcome.STUCK
                        if hybrid:
                            return
                        async with aclosing(self.voice.speak(Say(Situation.UNVERIFIED_REFERENCES), plan.request,
                                                             "error", metrics=run.metrics)) as events:
                            async for event in events:
                                yield event
                        return
                    if state.norms_job is not None:
                        state.norms_job.cancel()
                        state.norms_job = None
                    replace_candidate(state.messages, plan, completion.text, again.note, "".join(state.reply))
                    if again.revises:
                        state.revision_calls = len(state.calls)
                    apart = apart and not draft.shown
                    phase = again.phase
                    yield again.status
                    continue
                # A claim to have changed the document is held to the edits made since the last check that asked
                # for a change (FollowUp.revises): those of the first pass do not back the correction asked after them.
                since = state.revision_calls
                claimed = ((plan.document is not None or since is not None) and not edits(state.calls[since or 0:])
                           and edit_claims(completion.text))
                if claimed and since is not None and not state.repair_attempts["edit_claim"] and not state.answer_now:
                    state.repair_attempts["edit_claim"] += 1
                    replace_candidate(state.messages, plan, completion.text, UNEDITED_NOTE)
                    yield protocol.status(Step.SELF_CHECK, "Verifico le modifiche nel documento")
                    phase = Phase.REPAIR
                    continue
                # Told once, a reply that quotes only what the run's calls wrote restates them: the writer holds the
                # correction unfounded, and the reply says what the document holds.
                if claimed and not (since is not None and receipt(completion.text, written_text(state.calls))):
                    if inspection:
                        state.outcome = Outcome.PARTIAL
                        yield protocol.text("Il controllo automatico conferma solo i dati del documento indicati sopra. "
                                            "Le altre affermazioni della risposta precedente restano da verificare.")
                        yield protocol.DONE
                        return
                    if edits(state.calls):
                        state.outcome = Outcome.PARTIAL
                        yield protocol.error(UNEDITED)
                        return
                    state.outcome = Outcome.STUCK
                    yield protocol.error("Nessuna modifica verificata nel documento aperto.")
                    return
                if unsupported_web_report(plan.request, completion.text, state.web_searched, state.web_urls):
                    if (self.dispatcher.web.mode != "off" and not state.repair_attempts["web_report"]
                            and not state.answer_now and not state.consult_closed):
                        state.repair_attempts["web_report"] += 1
                        replace_candidate(state.messages, plan, completion.text, "Usa cerca_web per la consultazione "
                                          "richiesta. Riporta solo i link restituiti dallo strumento.")
                        yield protocol.status(Step.SELF_CHECK, "Verifico la consultazione web")
                        phase = Phase.REPAIR
                        continue
                    state.outcome = Outcome.WEB_UNVERIFIED
                    yield protocol.error("Manca un riscontro verificabile della consultazione web richiesta.")
                    return
                if (hybrid and plan.new_document and set(plan.public_goals) == {"draft"}
                        and completion.finish_reason != "length" and all(c.ok for c in state.calls)
                        and not state.split):
                    completion.text = "L’app ha confermato la creazione del documento."
                if completion.text:
                    for shown in self._show(run, draft, completion.text):
                        yield shown
                cut = completion.finish_reason == "length"
                ending = Say(Situation.LENGTH_LIMIT) if cut else None
                # A write whose effect nobody could settle (rfc/073) leaves the document for the user to check.
                outcome = Outcome.PARTIAL if cut or any(unsettled(c) for c in state.calls) else Outcome.DONE
                async with aclosing(self._end(run, outcome, ending, norms=True)) as events:
                    async for event in events:
                        yield event
                return
            if draft.shown:
                run.metrics.narration_shown = (run.metrics.narration_shown or 0) + 1
            apart = bool(state.reply)
            phase = Phase.STEP
            before_calls = len(state.calls)
            closed, asked = state.consult_closed, state.refused[Kind.SEARCH_LIMIT]
            async with aclosing(self.dispatcher.run_tools(run, completion)) as events:
                async for event in events:
                    yield event
            new_evidence = {item.source_id for item in state.consulted if item.text and item.origin not in {Origin.UNKNOWN, Origin.WEB_REFERENCE}}
            changed = edits(state.calls[before_calls:])
            if changed and (plan.source_fields or plan.edit_target == "fill_examples"):
                async with aclosing(self.dispatcher.readback(run)) as events:
                    async for event in events:
                        yield event
            revised_pages.update(page for call in changed
                                 if call.name in {"update_page", "update_block", "replace_text", "format_block"}
                                 and type(page := call.args.get("page")) is int and 1 <= page <= initial_pages)
            if changed or new_evidence - known_evidence:
                progressed_at = step
            known_evidence.update(new_evidence)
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
                state.answer_now = True
                state.messages.append({"role": "user", "content": ANSWER_NOW_NOTE})
                continue
            # Nothing open to read or export: no other format or retry finds one, so the model answers in chat now.
            if state.refused[Kind.NOTHING_OPEN] and not state.answer_now:
                state.answer_now = True
                state.messages.append({"role": "user", "content": ANSWER_NOW_NOTE})
                continue
            if not state.consult_closed and (state.refused[Kind.SEARCH_LIMIT] >= MAX_CONSULT_REFUSED
                                             or not state.can_consult()):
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
            # Under the planner the report holds an edit or a new document to its delivery check, so a model that only
            # resends what is already there is done (09-12: eight unchanged resends ran an edit into the step limit).
            if state.idle >= MAX_IDLE_STEPS and writes(state.calls) and (
                    hybrid or not (plan.edit_target or plan.new_document)):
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
        return (self.settings.stream_reply and not (run.plan.edit_target or run.plan.new_document) and not verification_request(run.plan.request)
                and not web_requested(run.plan.request) and not run.plan.critique and not run.plan.precedents
                and not edits(run.state.calls) and not run.state.answer_now)

    def _show(self, run: Run, draft: Draft, reviewed: str, writing: bool = False) -> Iterator[dict[str, Any]]:
        """The part of `reviewed`, a checked prefix of the step's reply, that the user does not have yet."""
        plan, state = run.plan, run.state
        piece = draft.take(reviewed)
        if piece is None:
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
        if getattr(run.plan, "new_document", False) and not any(c.ok and c.name == "create_document" for c in run.state.calls):
            if outcome in {Outcome.DONE, Outcome.DONE_IDLE, Outcome.ANALYSIS}:
                run.state.outcome = Outcome.PARTIAL if writes(run.state.calls) else Outcome.STUCK
            yield protocol.error(CREATE_PENDING)
            return
        if (getattr(run.plan, "source_fields", ()) and outcome in {Outcome.DONE, Outcome.DONE_IDLE, Outcome.ANALYSIS}
                and transfer_gap(run.plan.source_fields, run.state.calls)):
            run.state.outcome = Outcome.PARTIAL
            yield protocol.error(FIELDS_PENDING)
            return
        if (outcome in {Outcome.DONE, Outcome.DONE_IDLE} and getattr(run.plan, "export_format", "")
                and (run.plan.document is not None or any(c.ok and c.name == "create_document" for c in run.state.calls))
                and not any(c.ok and c.name in EXPORT_TOOLS for c in run.state.calls)):
            async with aclosing(self._export(run)) as events:
                async for event in events:
                    yield event
        if say is not None and self.settings.planner_provider == "local":
            said = bool(run.state.reply or writes(run.state.calls))
            async with aclosing(self.voice.speak(say, run.plan.request, "note" if said else "reply",
                                                 required=not said, metrics=run.metrics)) as events:
                async for event in events:
                    yield event
        if report:
            async with aclosing(self.phases.critique_report(run)) as events:
                async for event in events:
                    yield event
        if norms and not router.document_only(run.plan.request) and (not run.plan.reading or router.legal_intent(run.plan.request)):
            try:
                async with aclosing(self._norms(run, fresh)) as events:
                    async for event in events:
                        yield event
            except Exception:
                logging.getLogger(__name__).exception("norms card failed")
                run.metrics.norms = "failed"
        if run.state.evidence_audit:
            yield protocol.evidence(run.state.evidence_audit)
        yield protocol.DONE

    async def _export(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """The export the request orders (Plan.export_format), sent by the server through the gates as the model's
        calls are: a model that believes the app writes no such file cannot leave it out."""
        export = run.plan.export_format
        call = ToolCall(f"call_{uuid.uuid4().hex}", "export_pdf" if export == "pdf" else "export_file",
                        json.dumps({} if export == "pdf" else {"format": export}))
        async with aclosing(self.dispatcher.run_tools(run, Completion(tool_calls=[call]))) as events:
            async for event in events:
                yield event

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


APPLIED = "modifiche già applicate e conservate nel documento: "


def _applied(state: RunState) -> str:
    """What this run changed, as a fact: "...: 4 (pagine 1, 2)", or "...: nessuna"."""
    done = writes(state.calls)
    if not done:
        return APPLIED + "nessuna"
    pages = sorted({p for c in done if isinstance(p := c.args.get("page"), int)})
    where = f" (pagin{'a' if len(pages) == 1 else 'e'} {', '.join(map(str, pages))})" if pages else ""
    return f"{APPLIED}{len(done)}{where}"
