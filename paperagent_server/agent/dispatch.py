"""One message's tool calls: fixed where the server can fix them, refused by the first gate that objects
(gates.py), answered here when they consult the library or the case file, or sent to the app and waited for."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

from .. import protocol
from ..casefile.document_review import DocumentReview
from ..casefile.fascicolo import Store, as_productions
from ..casefile.provenance import consultation_evidence
from ..casefile.references import resolve_keys
from ..kit.config import Settings
from ..kit.evidence import Evidence, Origin
from ..kit.llm import Completion
from ..kit.rules import refusal
from ..legal import router, temporal
from ..legal.citations import UNVERIFIED
from ..legal.library import Library
from ..protocol import MAX_PAGE_WORDS, Step
from ..tools import ATTACHMENT_TOOLS, BY_NAME, SERIES_TOOLS, SERVER_TOOLS, WRITES_TEXT, offers
from . import critique
from .checks import Call, fix_call, resent_unfounded, text_of, walk_text
from .context import compact_tool_result
from .gates import (
    BEYOND_REQUEST,
    IDLE,
    GateCall,
    Kind,
    Parsed,
    Refusal,
    beyond_request,
    final_refusal,
    first_refusal,
    parse_arguments,
    places,
    whole_pages,
)
from .renumber import renumbered, shift_blocks
from .runstate import Plan, Run, RunState, Session, read_in_sources
from .scheduler import HEARTBEAT_S
from .series import expand
from .web_search import WebSearch

MERGED = "Pagina aggiunta al nuovo documento creato con create_document."
CUT_CALL = refusal("la chiamata era troppo lunga ed è stata troncata al limite di lunghezza, quindi non è stato fatto "
                   "nulla. Rifalla in più passaggi, UNA chiamata per messaggio: create_document con la sola prima "
                   f"pagina, al massimo {MAX_PAGE_WORDS} parole, poi add_page per ciascuna delle altre pagine. "
                   "Contenuto completo, nessuna pagina persa.")


def cut_kept(pages: int) -> str:
    """What the model is told of a create_document cut at the output limit whose first `pages` were kept."""
    return (f"la chiamata era troppo lunga ed è stata troncata al limite di lunghezza durante la pagina {pages + 1}: "
            f"le pagine da 1 a {pages}, complete, sono nel documento; la pagina {pages + 1} non c'è. Continua ora "
            f"con add_page dalla pagina {pages + 1}, UNA chiamata per messaggio, ognuna al massimo {MAX_PAGE_WORDS} "
            "parole, fino all'ultima pagina. Contenuto completo, nessuna pagina persa")


class Superseded(Exception):
    """A newer run on the same thread took over."""


class Dispatcher:
    def __init__(self, settings: Settings, library: Library, store: Store) -> None:
        self.settings = settings
        self.library = library
        self.store = store
        self.document_review = DocumentReview(settings.grammar_url)
        self.web = WebSearch(settings.web_search_provider, settings.brave_search_api_key)

    async def run_tools(self, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any]]:
        plan, state = run.plan, run.state
        completion.tool_calls = _without_copies(completion.tool_calls)
        parsed, fixes, merged = await self._parse_calls(run, completion)
        # This step changed nothing: every call either repeated the block's current text or was a copy.
        idle = bool(parsed) and all(p.refusal is not None and p.refusal.kind in IDLE for p in parsed)
        state.idle = state.idle + 1 if idle else 0
        # This step only answered the last one's final refusals with the same calls: REPEAT sees only the calls
        # the app ran, and these never reach it (measured: 12 identical refused insert_block, rfc/001).
        final = {final_refusal(p) for p in parsed}
        looped = bool(parsed) and None not in final and final <= state.refused_last
        state.looped = state.looped + 1 if looped else 0
        state.refused_last = frozenset(f for f in final if f is not None)
        state.messages.append(_assistant_message(completion, parsed, fixes))
        for p in parsed:
            if p.call_id in merged:
                content = json.dumps({"ok": True, "summary": MERGED}, ensure_ascii=False)
            elif p.refusal is not None:
                if p.args is not None:
                    # The reason travels too: the app shows the label only, the evals record why a draft went back.
                    yield protocol.status(Step.DRAFT_REJECTED, "Rivedo la bozza", p.refusal.message)
                content = json.dumps({"ok": False, "summary": p.refusal.message}, ensure_ascii=False)
            elif p.name in SERVER_TOOLS:
                # Answered here: the app never sees the legal library.
                run.metrics.tools[p.name] += 1
                yield (protocol.status(Step.CONSULT_ATTACHMENTS, "Consulto gli allegati") if p.name in ATTACHMENT_TOOLS
                       else protocol.status(Step.CONSULT_SOURCES, "Consulto le fonti"))
                result = await self._consult(plan, p.name, p.args or {}, state)
                content = compact_tool_result(result, state.consult_budget(self.settings.tool_result_budget_chars))
                state.consulted_chars += len(content)
                if p.name in {"copertura_fascicolo", "riesamina_allegato"}:
                    pass  # Operational metadata is never evidence for case facts or legal authority.
                elif p.name == "cerca_web":
                    state.consulted.append(Evidence.of(Origin.WEB_REFERENCE, content, scope=plan.session_id))
                elif (result.get("ok") and not str(result.get("summary", "")).startswith(
                        ("Nessun risultato", "Nessun passo"))):
                    found = consultation_evidence(
                        content, plan.doc_names, plan.internal, plan.precedents,
                        attachment=p.name in ATTACHMENT_TOOLS, ocr=plan.ocr_docs,
                        scope=plan.session_id, source_ids=plan.source_ids)
                    state.consulted.extend(found or (Evidence.of(Origin.UNKNOWN, content, scope=plan.session_id),))
                else:
                    state.consulted.append(Evidence.of(Origin.UNKNOWN, content, scope=plan.session_id))
            elif p.fill is not None:
                # A series (rfc/047): its pages reach the app one at a time, each recorded as the call it is; the
                # model reads the numbers.
                run.metrics.tools[p.name] += 1
                done, failed = 0, None
                for name, args in p.fill.calls:
                    call_id = f"call_{uuid.uuid4().hex[:10]}"
                    run.session.pending[call_id] = asyncio.get_running_loop().create_future()
                    run.metrics.tools[name] += 1
                    yield protocol.tool_call(call_id, name, args)
                    result = {}
                    async for beat in self._waited(run.session, call_id, result):
                        yield beat
                    state.calls.append(Call(name, args, result))
                    if not result.get("ok"):
                        failed = str(result.get("summary") or "")
                        break
                    done += 1
                state.table_fill = p.fill.counts(done)
                content = json.dumps(p.fill.summary(done, failed), ensure_ascii=False)
            else:
                run.metrics.tools[p.name] += 1
                if p.beyond:
                    state.beyond_request += 1
                    yield protocol.status(Step.DEGRADED, "Modifico anche parti non richieste",
                                          f"Cambiati anche blocchi che la richiesta non nomina: {places(p.beyond)}.")
                yield protocol.tool_call(p.call_id, p.name, p.args or {})
                result: dict[str, Any] = {}
                async for beat in self._waited(run.session, p.call_id, result):
                    yield beat
                result = _annotated(result, p, fixes.get(p.call_id))
                state.calls.append(Call(p.name, p.args or {}, result))
                content = compact_tool_result(result, self.settings.tool_result_budget_chars)
            state.messages.append({"role": "tool", "tool_call_id": p.call_id, "content": content})

    async def _parse_calls(self, run: Run, completion: Completion
                           ) -> tuple[list[Parsed], dict[str, list[str]], set[str]]:
        """Every call parsed, fixed and put through the gates, in order; the calls an app answer waits for get
        their future now. Returns the calls, the fixes noted per call id and the ids merged into a new document."""
        plan, state = run.plan, run.state
        loop = asyncio.get_running_loop()
        parsed: list[Parsed] = []
        fixes: dict[str, list[str]] = {}
        merged: set[str] = set()
        for call in completion.tool_calls:
            call_id = call.id or f"call_{uuid.uuid4().hex[:10]}"
            args, refused = parse_arguments(call.name, call.arguments)
            if args is not None and call.name in SERIES_TOOLS:
                # Not fixed, not merged: its arguments name a page and a table, and the pages it stands for are gated.
                series = await self._series(run, call_id, call.name, args, parsed, len(completion.tool_calls) == 1)
                if series.refusal is not None:
                    state.refused[series.refusal.kind] += 1
                parsed.append(series)
                continue
            cut, beyond = None, []
            if refused is not None and refused.kind == Kind.ARGUMENTS and completion.finish_reason == "length":
                # Cut at the output limit: the same call again hits the same wall, page by page it fits.
                state.split = True
                refused = Refusal(Kind.ARGUMENTS, CUT_CALL)
                if (kept := whole_pages(call.name, call.arguments)) is not None:
                    # The pages written whole are kept, the work goes on from the one cut (rfc/046 C4): writing
                    # them again cost the run the minutes of a whole call.
                    (args, cut), refused = kept, None
                    state.salvaged += cut
            if args is not None:
                # Fixed here rather than sent back: a made-up date or an unsorted chronology costs a rewrite.
                # In a thread: a date the passages do not hold is looked up in the whole case file.
                args, notes, evidence_args = await asyncio.to_thread(_fixed, plan, state, call.name, args)
                if notes:
                    fixes[call_id] = notes
                if shifted := shift_blocks(call.name, args, [(p.name, p.args) for p in parsed
                                                             if p.refusal is None and p.args is not None]):
                    args, note = shifted
                    fixes.setdefault(call_id, []).append(note)
                if cut is not None:
                    # A note of this call: the history then holds the pages kept, as valid JSON.
                    fixes.setdefault(call_id, []).append(cut_kept(cut))
                pages = await self._new_document_pages(plan, call.name, args, parsed)
                gate_call = GateCall(plan, state, call.name, args, parsed, self.library, self.store,
                                     joins=pages is not None, document_review=self.document_review,
                                     evidence_args=evidence_args, edit_scope=self.settings.edit_scope)
                refused = await first_refusal(gate_call)
                if refused is None and state.spent[BEYOND_REQUEST]:
                    # Refused once for the blocks it changed beyond the request and sent again: the model insists,
                    # the call goes through and the lawyer sees which blocks (rfc/046 D2).
                    beyond = await asyncio.to_thread(beyond_request, gate_call)
                if pages is not None and refused is None:
                    # Through the same gates as any page: merged, it would reach the app with no check of its own.
                    _join(pages, args)
                    merged.add(call_id)
                    parsed.append(Parsed(call_id, call.name, args, None))
                    continue
            if refused is not None:
                # Every refusal by its kind, in the run log: a run that ends at the step limit says why.
                state.refused[refused.kind] += 1
            parsed.append(Parsed(call_id, call.name, args, refused, beyond))
            if refused is None and call.name not in SERVER_TOOLS:
                # Registered before any call is announced, so a fast result is never lost.
                run.session.pending[call_id] = loop.create_future()
        return parsed, fixes, merged

    async def _new_document_pages(self, plan: Plan, name: str, args: dict[str, Any], parsed: list[Parsed]
                                  ) -> list[Any] | None:
        """create_document + add_page in one message: the model meant one document, so the page joins it (sent on
        its own it would fail - the document does not exist yet). The pages it would join, or None."""
        if name != "add_page" or not isinstance(args.get("page"), dict):
            return None
        created = next((p.args for p in parsed if p.name == "create_document" and p.refusal is None), None)
        if created is None or not isinstance(created.get("pages"), list) or await asyncio.to_thread(
                router.audit, self.library, f"{plan.known}\n{text_of(plan.document)}\n{plan.sources}", text_of(args)):
            return None
        return created["pages"]

    async def _consult(self, plan: Plan, name: str, args: dict[str, Any], state: RunState | None = None) -> dict[str, Any]:
        try:
            if name == "cerca_web":
                return await self.web.search(args.get("query"))
            if name == "cerca_negli_allegati":
                return await asyncio.to_thread(self.store.search_tool, plan.session_id, str(args.get("query", "")),
                                               str(args.get("allegato") or ""))
            if name == "leggi_allegato":
                return await asyncio.to_thread(self.store.read_tool, plan.session_id, str(args.get("allegato") or ""),
                                               str(args.get("pagine") or ""), int(args.get("offset") or 0))
            if name == "riesamina_allegato":
                return await asyncio.to_thread(self.store.reprocess_tool, plan.session_id,
                                               str(args.get("allegato") or ""), str(args.get("pagine") or ""))
            if name == "copertura_fascicolo":
                initial = consultation_evidence(plan.passages, plan.doc_names, plan.internal, plan.precedents,
                                                attachment=True, ocr=plan.ocr_docs,
                                                scope=plan.session_id, source_ids=plan.source_ids)
                supplied: dict[int, set[int]] = {}
                for evidence in (*initial, *(state.consulted if state else [])):
                    if evidence.document is not None and evidence.page is not None:
                        supplied.setdefault(evidence.document, set()).add(evidence.page)
                return await asyncio.to_thread(self.store.coverage_tool, plan.session_id,
                                               str(args.get("allegato") or ""), supplied)
            explicit = str(args.get("data_vigenza") or "")
            as_of = temporal.requested_date(plan.request, explicit) or temporal.requested_date(plan.conversation)
            return await asyncio.to_thread(router.search, self.library, str(args.get("query", "")),
                                           str(args.get("fonte", "tutte")), as_of or "")
        except Exception:  # noqa: BLE001 - a broken library or case file must never end the run
            return {"ok": False, "summary": "La consultazione non risponde: non citare ciò che non hai già."}

    async def _waited(self, session: Session, call_id: str, result: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """The heartbeats while the app runs a call, to pass on; its result is written into `result`."""
        async with aclosing(self._wait(session, call_id)) as beats:
            async for beat in beats:
                if beat.get("type") == "ping":
                    yield beat
                else:
                    result.update(beat)

    async def _series(self, run: Run, call_id: str, name: str, args: dict[str, Any], parsed: list[Parsed],
                      alone: bool) -> Parsed:
        """A series call (rfc/047), expanded on the document as the app holds it now and refused whole at the first
        of its pages a gate refuses: through the same gates as any page, or the cells would reach the app with no
        check of their own."""
        plan, state = run.plan, run.state

        def refused(kind: Kind, message: str) -> Parsed:
            return Parsed(call_id, name, args, Refusal(kind, message))

        if not offers(BY_NAME[name], self.settings):
            return refused(Kind.UNKNOWN_TOOL, f'Strumento sconosciuto "{name}".')
        if not alone:
            return refused(Kind.ARGUMENTS, refusal(f"{name} va inviata da sola, in un messaggio senza altre chiamate: "
                                                   "le pagine che aggiunge spostano i numeri delle pagine successive."))
        gate_call = GateCall(plan, state, name, args, parsed, self.library, self.store,
                             document_review=self.document_review, edit_scope=self.settings.edit_scope)
        if (stopped := await first_refusal(gate_call)) is not None:
            return Parsed(call_id, name, args, stopped)
        try:
            attachment, tables = await asyncio.to_thread(self.store.tables, plan.session_id,
                                                         str(args.get("allegato") or ""))
        except LookupError as e:
            return refused(Kind.ARGUMENTS, refusal(str(e)))
        document = await asyncio.to_thread(critique.apply, plan.document, state.calls)
        fill = expand(document, args, attachment, tables)
        if isinstance(fill, str):
            return refused(Kind.ARGUMENTS, refusal(fill))
        for row, (page_tool, page_args) in zip(fill.rows, fill.calls, strict=True):
            page_call = GateCall(plan, state, page_tool, page_args, parsed, self.library, self.store,
                                 document_review=self.document_review, edit_scope=self.settings.edit_scope)
            if (stopped := await first_refusal(page_call)) is not None:
                return refused(stopped.kind, f"Riga {row} della tabella: {stopped.message} Correggi la pagina modello, "
                                             f"poi rimanda {name}.")
        return Parsed(call_id, name, args, None, fill=fill)

    async def _wait(self, session: Session, call_id: str) -> AsyncIterator[dict[str, Any]]:
        """The app's result for one call, with heartbeats while the user decides."""
        future = session.pending[call_id]
        deadline = time.monotonic() + self.settings.tool_timeout_s
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    yield {"ok": False, "summary": "L'app non ha restituito il risultato in tempo."}
                    return
                done, _ = await asyncio.wait({future}, timeout=min(HEARTBEAT_S, remaining))
                if done:
                    if future.cancelled():
                        raise Superseded()
                    yield future.result()
                    return
                yield protocol.PING
        finally:
            session.pending.pop(call_id, None)


def _join(pages: list[Any], args: dict[str, Any]) -> None:
    """The page of an add_page, put into the pages of the document created in the same message."""
    position = args.get("position")
    if isinstance(position, int) and 1 <= position <= len(pages):
        pages.insert(position - 1, args["page"])
    else:
        pages.append(args["page"])


def _without_copies(calls: list[Any]) -> list[Any]:
    """A model stuck repeating itself can emit one call a hundred times in a message: the exact copies are
    dropped before anything runs, so they cost neither a refusal each nor the context those refusals fill."""
    seen: set[tuple[str, str]] = set()
    return [c for c in calls if (c.name, c.arguments) not in seen and not seen.add((c.name, c.arguments))]


def _assistant_message(completion: Completion, parsed: list[Parsed], fixes: dict[str, list[str]]) -> dict[str, Any]:
    """The assistant turn for the history: the calls as the model made them, or as fixed."""
    return {
        "role": "assistant",
        "content": completion.text,
        "tool_calls": [
            # Arguments that do not parse (a call cut at the output limit) go back as {}: llama-server parses
            # the history too, and would refuse every later step of the run. The refusal says what was wrong.
            {"id": p.call_id, "type": "function", "function": {"name": p.name, "arguments": (
                "{}" if p.args is None else
                json.dumps(p.args, ensure_ascii=False) if p.call_id in fixes else call.arguments)}}
            for p, call in zip(parsed, completion.tool_calls)
        ],
    }


def _annotated(result: dict[str, Any], p: Parsed, notes: list[str] | None) -> dict[str, Any]:
    """The app's result with what the server corrected before applying and how the block numbers moved."""
    if notes:
        result = {**result, "summary": f"{result.get('summary', '')} (Corretto prima di applicare: "
                                       f"{'; '.join(notes)}.)"}
    if result.get("ok") and (moved := renumbered(p.name, p.args)):
        result = {**result, "summary": f"{result.get('summary', '')} {moved}"}
    return result


def _fixed(plan: Plan, state: RunState, name: str, args: dict[str, Any]
           ) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """The call with what the server corrects itself, and a note of each correction for the model."""
    read, case_file = read_in_sources(plan, state), state.case_file
    # Literal there: a date of the law the model read ("D.Lgs. 9 ottobre 2002, n. 231") is no made-up date.
    args, notes = fix_call(plan.prompt, plan.document, name, args, plan.today, read.all_text, case_file)
    if name in WRITES_TEXT and state.unfounded:
        args, written = resent_unfounded(plan.prompt, plan.document, name, args, plan.today, plan.case_facts, read,
                                         case_file, state.unfounded)
        notes += written
    if name == "create_document" and isinstance(args.get("pages"), list):
        pages = list(args["pages"])
        while len(pages) > 1 and isinstance(pages[-1], dict) and not pages[-1].get("title") and not any(
                text_of(block).strip() for block in pages[-1].get("blocks", [])):
            pages.pop()
            notes.append("pagina finale vuota rimossa")
        args = {**args, "pages": pages}
    if name in WRITES_TEXT:
        args, cases = _fix_case_law(args, f"{plan.known}\n{text_of(plan.document)}")
        if cases:
            notes.append(f"giurisprudenza non verificabile ({'; '.join(cases)}) sostituita con {UNVERIFIED}")
    # Immutable-by-construction snapshot: walk_text returns new containers. Keep the page until verification.
    evidence_args = walk_text(args, lambda v: resolve_keys(v, plan.doc_names) if isinstance(v, str) else v)
    if name in WRITES_TEXT and plan.doc_names:
        # Filed documents cite productions, not file names: "[perizia.pdf, p. 3]" -> "(doc. 4)";
        # the client's own notes are not produced at all.
        # Never the text a replace_text looks for: that is the document's, "(doc. 1)" included.
        produce = (lambda v: as_productions(resolve_keys(v, plan.doc_names), plan.doc_names,
                                            plan.internal, plan.aliases, plan.precedents)
                   if isinstance(v, str) else v)
        cited = ({**args, "replace": produce(args.get("replace", ""))} if name == "replace_text"
                 else walk_text(args, produce))
        if cited != args:
            args = cited
            notes.append("riferimenti agli allegati scritti come (doc. N), note interne non citate")
    return args, notes, evidence_args


def _fix_case_law(args: dict[str, Any], known: str) -> tuple[dict[str, Any], list[str]]:
    """Every string of the call with unverifiable case law the user did not give replaced."""
    replaced: list[str] = []

    def fix(value: Any) -> Any:
        if not isinstance(value, str):
            return value
        text, found = router.fix_case_law(known, value)
        replaced.extend(found)
        return router.strip_source_headers(text)

    return walk_text(args, fix), replaced
