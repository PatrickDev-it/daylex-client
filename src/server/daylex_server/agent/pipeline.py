"""The structured phases around the tool loop: each a schema-constrained generation in its own slot, checked on
the pages before anything reaches the user.

Before the loop: the case analysis card (which can answer the request by itself), the critique's points and the
matrix of each precedent. After the replies: the critique's points judged on the document, what the document
attributes to a precedent checked on its pages, and the norms card. A phase that fails costs its card, never the
run.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

from .. import protocol
from ..casefile import analysis, excerpts, matrix, outline
from ..casefile.fascicolo import Store
from ..casefile.provenance import consultation_evidence, page_evidence
from ..kit.llm import LlmError
from ..legal import query_plan, router
from ..legal.library import Library
from ..legal.retrieval import LegalProvider
from ..legal.temporal import requested_date
from ..protocol import Component, Step
from . import critique, support
from .admission import PASSAGES_OMITTED, Admission, PreflightError
from .checks import Call, apply, writes, written_text
from .pair import Pair
from .runstate import Phase, Run
from .scheduler import STRUCTURED_SAMPLING, Scheduler
from .situations import Say, Situation
from .voice import Voice

ANSWERED: dict[str, Any] = {"type": "answered"}
MAPPED_PRECEDENTS = 2
_CALL_FAILURES = (LlmError, OSError)
_PHASE_FAILURES = (LlmError, OSError, ValueError, KeyError, TypeError)
ANALYSIS_MATERIAL_FLOOR = 3000
ANALYSIS_MATERIAL_KEPT = (3, 4)


def _cited(plan: Any) -> list[tuple[int, str]]:
    """The precedents a run maps and checks: (index, label), in the order the conversation cites them."""
    return list(plan.precedents.items())[:MAPPED_PRECEDENTS]


def _pages_shown(pages: list[int]) -> str:
    out: list[str] = []
    for page in sorted(set(pages)):
        if out and "-" not in out[-1] and int(out[-1]) == page - 1:
            out[-1] = f"{out[-1]}-{page}"
        elif out and "-" in out[-1] and int(out[-1].split("-")[1]) == page - 1:
            out[-1] = f"{out[-1].split('-')[0]}-{page}"
        else:
            out.append(str(page))
    return ", ".join(out)


class Phases:
    def __init__(self, scheduler: Scheduler, admission: Admission, library: Library, store: Store,
                 *, voice: Voice | None = None, pair: Pair | None = None) -> None:
        self.scheduler = scheduler
        self.voice = voice
        self.pair = pair
        self.admission = admission
        self.library = library
        self.store = store

    async def _json(self, run: Run, messages: list[dict[str, Any]], schema: dict[str, Any], max_tokens: int,
                    into: dict[str, Any], shown: dict[str, Any] | None = None, *,
                    phase: Phase) -> AsyncIterator[dict[str, Any]]:
        """One structured generation: `shown`, a status, again with the words written so far while it runs; its
        events; and its JSON put in `into`."""
        progress = None
        if shown is not None:
            yield shown
            progress = (Step(shown["kind"]), shown["label"])
        async with aclosing(self.scheduler.structured(messages, schema, max_tokens, run.metrics,
                                                      progress=progress, phase=phase)) as events:
            async for event in events:
                if event["type"] == "json":
                    into.update(event["data"])
                else:
                    yield event

    def needs_law(self, run: Run) -> bool:
        plan = run.plan
        request = plan.request or plan.prompt
        return bool(self.library and self.library.available and not router.document_only(request)
                    and ("research" in plan.public_goals or router.legal_intent(request)))

    async def retrieve_law(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """One optional query plan; failed expansion preserves admitted sources and cannot inject generated law."""
        if not self.needs_law(run):
            return
        original = list(run.state.messages)
        try:
            as_of = requested_date(run.plan.prompt) or requested_date(run.plan.conversation) or ''
            messages = query_plan.messages(run.plan.prompt)
            if not await self.admission.fits_structured(messages, query_plan.MAX_TOKENS, query_plan.SCHEMA):
                run.metrics.legal_retrieval = {'skippedCapacity': 1}
                return
            yield protocol.status(Step.CONSULT_SOURCES, "Cerco i riferimenti normativi pertinenti")
            data = {}
            async with aclosing(self.scheduler.structured(messages, query_plan.SCHEMA, query_plan.MAX_TOKENS,
                    run.metrics, sampling=query_plan.SAMPLING, phase=Phase.LAW_QUERY)) as events:
                async for event in events:
                    if event.get('type') == 'json':
                        data.update(event['data'])
                    else:
                        yield event
            provider = LegalProvider(self.library, as_of=as_of)
            result, stats = await asyncio.to_thread(query_plan.retrieve, provider, run.plan.prompt, data)
            block = await asyncio.to_thread(query_plan.render, provider, result)
            run.metrics.legal_retrieval = stats
            if not block:
                return
            note = "FONTI RECUPERATE DAL CORPUS (verificare pertinenza e applicabilità):\n" + block
            run.state.put_in_request(note, original[-1]['content'])
            await self.admission.fit(run.state.messages, run.plan.sources, run.plan.passages, run.state.matrix_note,
                                     app=run.state.app)
            if note not in run.state.messages[-1]['content']:
                run.state.messages = original
                run.metrics.legal_retrieval['skippedCapacity'] = 1
                return
            run.state.consulted.extend(consultation_evidence(block, {}, frozenset(), {},
                                                             attachment=False, scope=run.plan.session_id))
        except (*_PHASE_FAILURES, PreflightError):
            run.state.messages = original
            run.metrics.legal_retrieval = {'failed': 1}
            logging.getLogger(__name__).exception("legal query planning failed; retained admitted sources")

    async def quote_attachment(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        plan = run.plan
        choice = excerpts.chosen_option(plan.request, plan.history)
        if (len(plan.doc_names) != 1 or plan.internal or plan.precedents or plan.ocr_docs or plan.degraded
                or plan.edit_target or plan.new_document or not (choice or excerpts.requested(plan.request))
                or not (choice or plan.reading or "in chat" in plan.request.casefold() or excerpts.direct_quote(plan.request))
                or set(plan.public_goals) - {"answer", "summarize", "research", "clarify"}):
            return
        pages = await asyncio.to_thread(self.store.analysis_pages, plan.session_id, plan.passages,
                                        excerpts.MAX_CHARS + 1, expected_sources=plan.source_ids)
        if not pages or any(plan.doc_names.get(n) != name for n, name, _, _ in pages):
            return
        sources = page_evidence(pages, scope=plan.session_id, source_ids=plan.source_ids)
        spans = excerpts.choices(sources)
        if not spans:
            return
        data = {}
        if choice:
            data = {"status": "selected", "indices": excerpts.choice_indices(choice, spans)}
        elif (first := excerpts.opening(plan.request, spans) or excerpts.named(plan.request, spans)
                or excerpts.headed(plan.request, spans) or excerpts.principal(plan.request, spans)) is not None:
            data = {"status": "selected", "indices": [first]}
        else:
            try:
                contract = excerpts.schema(plan.request)
                async with aclosing(self._json(run, excerpts.messages(plan.request, spans), contract, 100,
                                               data, phase=Phase.ANALYSIS)) as events:
                    async for event in events:
                        yield event
                if contract is excerpts.SINGLE_SELECTION and data.get("status") == "selected":
                    data["indices"] = [data.get("index")]
            except LlmError:
                reason = "La lettura del passaggio si è interrotta. Riprova a cercare la citazione."
                yield protocol.clarification("Lettura interrotta", reason)
                yield protocol.error(reason)
                return
            data = excerpts.settled(data, spans)
        selected = (excerpts.answer(data.get("indices"), spans, plan.session_id, plan.request)
                    if data.get("status") == "selected" else None)
        if selected:
            text, run.state.evidence_audit = selected
            run.state.reply.append(text)
            yield protocol.text(text)
            yield ANSWERED
        else:
            options = excerpts.alternatives(data.get("indices"), spans) if data.get("status") == "unclear" else []
            run.state.clarification_requested = True
            yield protocol.clarification("Passaggio da individuare", excerpts.CLARIFICATION, options)
            yield protocol.error(excerpts.CLARIFICATION)

    async def analyse(self, run: Run, *, narrate: bool = True) -> AsyncIterator[dict[str, Any]]:
        """The case analysis card, with its summary as the reply, then ANSWERED. On failure nothing is shown and the
        run goes on as a normal answer."""
        plan = run.plan
        try:
            pages = await asyncio.to_thread(self.store.analysis_pages, plan.session_id, plan.passages, analysis.MATERIAL_CHARS)
            total = len(plan.doc_names)
            limit = analysis.MATERIAL_CHARS
            compact = self.scheduler.settings.short_analysis
            schema = analysis.analysis_schema(compact)
            tokens = analysis.ANALYSIS_SHORT_MAX_TOKENS if compact else analysis.ANALYSIS_MAX_TOKENS
            while True:
                chosen = analysis.material(pages, plan.passages, limit)
                sources = await asyncio.to_thread(analysis.case_sources, self.library, plan.prompt, chosen)
                messages = analysis.analysis_messages(plan.prompt, chosen, sources, total, plan.precedents, compact)
                if await self.admission.fits_structured(messages, tokens, schema):
                    break
                if limit < ANALYSIS_MATERIAL_FLOOR:
                    raise LlmError("case file too large for the analysis")
                limit = limit * ANALYSIS_MATERIAL_KEPT[0] // ANALYSIS_MATERIAL_KEPT[1]
            shown = protocol.status(Step.ANALYSIS, f"Analizzo i collegamenti tra {total} documenti e le norme"
                                    if total else "Analizzo i collegamenti tra i fatti e le norme")
            data: dict[str, Any] = {}
            async with aclosing(self._json(run, messages, schema, tokens,
                                           data, shown, phase=Phase.ANALYSIS)) as events:
                async for event in events:
                    yield event
            yield protocol.status(Step.ANALYSIS_VERIFY, "Verifico ogni collegamento sugli atti")
            if compact:
                data = await asyncio.to_thread(analysis.expand_analysis, data, chosen, plan.prompt, self.library)
            origins = await asyncio.to_thread(analysis.origins, self.library, plan.prompt,
                                              "\n".join(p[3] for p in chosen), [], sources)
            props = await asyncio.to_thread(analysis.validate_analysis, data, chosen, plan.prompt, self.library,
                                            origins)
            run.metrics.analysis = {"links": len(props["links"]), "dropped": len(props["dropped"]),
                                    "strategies": len(props["strategies"])}
            supplied = {(n, page): [body] for n, _, page, body in chosen}
            await asyncio.to_thread(self.store.record_delivery, plan.session_id, supplied)
            complete, missing = await asyncio.to_thread(self.store.review_coverage, plan.session_id, supplied)
            facts = analysis.analysis_facts(props, 0 if complete else missing)
        except _PHASE_FAILURES:
            logging.getLogger(__name__).exception("case analysis failed")
            run.metrics.analysis = None
            yield protocol.status(Step.ANALYSIS_SKIPPED, "Rispondo senza l'analisi strutturata")
            return
        if not props["links"]:
            yield protocol.status(Step.ANALYSIS_SKIPPED, "Proseguo la verifica sui materiali disponibili")
            return
        if narrate and self.voice is not None:
            async with aclosing(self.voice.speak(Say(Situation.ANALYSIS, facts), plan.request, metrics=run.metrics,
                                                 required=False)) as events:
                async for event in events:
                    yield event
        yield protocol.ui(Component.CASE_ANALYSIS, props)
        yield ANSWERED

    async def checklist(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """The user's critique as numbered points, each with the sentences of the document that carry the error,
        put in the request for the model to work through. On failure the run goes on with the critique as written."""
        plan, state = run.plan, run.state
        try:
            data: dict[str, Any] = {}
            async with aclosing(self._json(run, critique.checklist_messages(plan.critique, plan.document),
                                           critique.checklist_schema(), critique.CHECKLIST_MAX_TOKENS, data,
                                           protocol.status(Step.CHECKLIST, "Elenco i punti della critica"),
                                           phase=Phase.CRITIQUE)) as events:
                async for event in events:
                    yield event
            state.checklist = critique.checklist(data, plan.document)
            if not state.checklist:
                return
            run.metrics.critique = {"points": len(state.checklist),
                                    "located": sum(bool(p["quotes"]) for p in state.checklist)}
            original = state.messages[-1]
            state.put_in_request(critique.checklist_note(state.checklist), original["content"])
            try:
                await self.admission.fit(state.messages, plan.sources, plan.passages, state.matrix_note, app=state.app)
            except PreflightError:
                state.messages[-1] = original
            yield protocol.status(Step.CHECKLIST_READY, f"Punti della critica da correggere: {len(state.checklist)}",
                                  "; ".join(p["problem"] for p in state.checklist))
        except _PHASE_FAILURES:
            logging.getLogger(__name__).exception("critique checklist failed")
            state.checklist = []
            run.metrics.critique = "failed"

    async def matrix(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """The matrix of each precedent, before anything is written: built once per document and kept in the case
        file, put in the request. On failure the run goes on without it."""
        plan, state, metrics = run.plan, run.state, run.metrics
        try:
            pages = await asyncio.to_thread(self.store.pages, plan.session_id, {i for i, _ in _cited(plan)})
            notes: list[str] = []
            for index, label in _cited(plan):
                async with aclosing(self._matrix_of(run, pages, index, label)) as events:
                    async for event in events:
                        yield event
                if index not in state.matrices:
                    continue
                if not plan.critique and (note := matrix.note(label, state.matrices[index])):
                    notes.append(note)
            metrics.matrix = {str(i): sum(map(len, m.values())) for i, m in state.matrices.items()}
            if not notes:
                return
            original = state.messages[-1]["content"]
            state.matrix_note = "\n\n".join(notes)
            state.put_in_request(state.matrix_note, original)
            metrics.matrix_room = "full"
            lean = original.replace(plan.passages, PASSAGES_OMITTED) if plan.passages else original
            if await self.admission.count(state.messages, state.app) > self.admission.limit and lean != original:
                metrics.matrix_room = "no_passages"
                state.put_in_request(state.matrix_note, lean)
            if await self.admission.count(state.messages, state.app) > self.admission.limit:
                metrics.matrix_room = "short"
                state.matrix_note = "\n\n".join(
                    n for i, label in _cited(plan) if i in state.matrices
                    and (n := matrix.note(label, state.matrices[i], matrix.NOTE_CHARS // 2)))
                state.put_in_request(state.matrix_note, lean)
            if await self.admission.count(state.messages, state.app) > self.admission.limit:
                state.messages[-1] = {**state.messages[-1], "content": original}
                state.matrix_note = ""
                metrics.matrix_room = "dropped"
                return
            yield protocol.status(Step.MATRIX_READY, "Matrice della sentenza pronta: "
                                  + matrix.status_line(*state.matrices.values()))
        except _PHASE_FAILURES:
            logging.getLogger(__name__).exception("matrix failed")
            metrics.matrix = "failed"

    async def _matrix_of(self, run: Run, pages: list[tuple[int, str, int, str]], index: int,
                         label: str) -> AsyncIterator[dict[str, Any]]:
        """One precedent's matrix into the run's state: from the case file when built before, else built now."""
        plan = run.plan
        secs, _ = await asyncio.to_thread(self.store.outline, plan.session_id, index)
        parts = matrix.batches(pages, index, plan.prompt, secs=secs)
        if not parts:
            return
        jobs = [(matrix.messages(label, part, plan.prompt, secs), matrix.schema(), matrix.MATRIX_MAX_TOKENS)
                for part in parts]
        identity = {"request": plan.prompt, "pages": [p for p in pages if p[0] == index], "jobs": jobs,
                    "model": self.scheduler.settings.model, "build": self.scheduler.settings.llm_build,
                    "sampling": STRUCTURED_SAMPLING}
        digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        key = f"matrix-v{matrix.VERSION}-{index}-{digest}"
        data = await asyncio.to_thread(self.store.note, plan.session_id, key)
        if data is None:
            read = sorted(p for part in parts for p, _ in part)
            total = sum(1 for p in pages if p[0] == index)
            if secs:
                law = next((s.start for s in secs if s.part == outline.LAW), 0)
                yield protocol.status(Step.JUDGMENT_STRUCTURE, f"Leggo la struttura di {label}",
                                      f"{total} pagine; il Fatto (racconto del processo e motivi delle "
                                      "parti) " + (f"fino a p. {law}, poi il Diritto (la Corte)" if law
                                                   else "e il Diritto"))
            yield protocol.status(Step.MATRIX, f"Costruisco la matrice di {label}",
                                  f"leggo in {len(parts)} parti le pagine {_pages_shown(read)} di {total}: "
                                  "fatti accertati, decisione, ratio, tesi delle parti, ragionamento dei giudici "
                                  "di merito, cronologia, importi")
            found: list[dict[str, Any]] = []
            failed = False
            async with aclosing(self.scheduler.gather(jobs, run.metrics, phase=Phase.MATRIX)) as events:
                async for event in events:
                    if event["type"] != "part":
                        yield event
                        continue
                    failed = failed or event["data"] is None
                    part = matrix.validate(event["data"] or {}, parts[event["index"]], secs)
                    found.append(part)
                    pages_read = _pages_shown([p for p, _ in parts[event["index"]]])
                    got = [f"{len(part[k])} {name}" for k, name in (
                        ("ratio", "ragioni della decisione"), ("decisione", "decisioni"),
                        ("tesi_delle_parti", "tesi delle parti"),
                        ("giudici_di_merito", "passi dei giudici di merito"), ("cronologia", "date"),
                        ("importi", "importi")) if part.get(k)]
                    yield protocol.status(Step.MATRIX_PART, f"Matrice: letta la parte {len(found)} di {len(parts)}",
                                          f"pp. {pages_read}: " + (", ".join(got) or "nessuna voce verificata"))
            data = matrix.merge(found)
            if not failed:
                await asyncio.to_thread(self.store.save_note, plan.session_id, key, data)
            if any(data.values()):
                yield protocol.ui(Component.MATRIX, matrix.card(label, data, read))
        run.state.matrices[index] = data

    async def check_support(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """What the document attributes to each precedent, read on the precedent's pages (support.py). In a
        critique turn the whole document, else the sentences this run wrote."""
        plan, state, calls = run.plan, run.state, run.state.calls
        final = apply(plan.document, calls)
        written = None if plan.critique else written_text(calls)
        since = state.support_calls
        changed = written_text(calls[since:]) if since is not None else None
        earlier = {label: (found, clashes) for label, found, clashes, _ in state.support}
        pages = await asyncio.to_thread(self.store.pages, plan.session_id, {i for i, _ in _cited(plan)})
        results = []
        for index, label in _cited(plan):
            own = {p[2]: p[3] for p in pages if p[0] == index}
            secs, _ = await asyncio.to_thread(self.store.outline, plan.session_id, index)
            loose = support.unqualified(final, matrix.natures(state.matrices.get(index, {})), written)
            kept: list[dict[str, Any]] = []
            standing: list[dict[str, Any]] = []
            if changed is not None and label in earlier:
                kept, standing = support.carried(*earlier[label], final, changed)
                found = support.claims(final, [label], changed)
            else:
                found = support.claims(final, [label], written)
            clashes: list[dict[str, Any]] = []
            if found and own:
                chosen = support.sources(found, own, court=outline.court_pages(secs, sorted(own.items()))
                                         if secs else None, reasons=list(dict.fromkeys(
                                             r["pagina"] for r in state.matrices.get(index, {}).get("ratio", []))))
                yield protocol.status(Step.CLAIMS_CHECK, f"Controllo su {label} ciò che il documento le attribuisce",
                                      f"{len(found)} affermazioni, sulle pagine {', '.join(str(p) for p, _ in chosen)}")
                data: dict[str, Any] = {}
                try:
                    async with aclosing(self._json(run, support.messages(label, found, chosen, final, secs),
                                                   support.schema(len(found)), support.SUPPORT_MAX_TOKENS,
                                                   data, phase=Phase.SUPPORT)) as events:
                        async for event in events:
                            yield event
                except _CALL_FAILURES:
                    logging.getLogger(__name__).exception("support check failed")
                found, clashes = support.judge(found, data, own, final, secs)
            results.append((label, kept + found, standing + clashes, loose))
        state.support = results
        state.support_calls = len(calls)
        run.metrics.support = [{"claims": len(f), "problems": len(support.problems(f)), "clashes": len(c),
                                "unqualified": len(u)} for _, f, c, u in results]

    async def verify_critique(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """Every point of the critique judged on the document as this run leaves it."""
        plan, state = run.plan, run.state
        final = apply(plan.document, state.calls)
        critique.still_there(state.checklist, final)
        yield protocol.status(Step.CRITIQUE_VERIFY, "Verifico ogni punto della critica sul documento")
        data: dict[str, Any] = {}
        try:
            async with aclosing(self._json(run, critique.verify_messages(state.checklist, final),
                                           critique.verify_schema(len(state.checklist)), critique.VERIFY_MAX_TOKENS,
                                           data, phase=Phase.CRITIQUE)) as events:
                async for event in events:
                    yield event
        except _CALL_FAILURES:
            logging.getLogger(__name__).exception("critique verification failed")
        critique.judge(state.checklist, data, final)
        state.critique_calls = len(state.calls)
        run.metrics.critique_open = len(critique.open_points(state.checklist))

    async def critique_report(self, run: Run) -> AsyncIterator[dict[str, Any]]:
        """The server's table of the critique's points, after the reply, checked again if the document changed;
        then what the document attributes to a precedent, checked on its pages."""
        plan, state = run.plan, run.state
        if state.checklist:
            if state.critique_calls != len(state.calls):
                async with aclosing(self.verify_critique(run)) as events:
                    async for event in events:
                        yield event
            yield protocol.text(critique.report(state.checklist))
        if plan.precedents and writes(state.calls):
            if state.support_calls != len(state.calls):
                async with aclosing(self.check_support(run)) as events:
                    async for event in events:
                        yield event
            for label, found, clashes, loose in state.support:
                if text := support.report(found, clashes, loose, label):
                    yield protocol.text(text)

    async def explain(self, run: Run, reply: str, calls: list[Call]) -> AsyncIterator[dict[str, Any]]:
        """The norms card: the verified articles this run cited, explained on the facts. Never fails the run."""
        plan, metrics = run.plan, run.metrics
        if not self.library.available:
            return
        written = written_text(calls)
        try:
            as_of = requested_date(plan.request) or requested_date(plan.conversation)
            origins = await asyncio.to_thread(analysis.origins, self.library, plan.prompt, plan.passages,
                                              [a for p in plan.playbooks for a in p.anchors], plan.sources)
            norms = await asyncio.to_thread(analysis.cited_norms, self.library, f"{reply}\n{written}", origins,
                                            analysis.explained_in(plan.history) if not as_of else frozenset(), as_of)
            if not norms:
                return
            others = await asyncio.to_thread(analysis.alternatives, self.library, plan.sources, norms, as_of)
            lines = self.scheduler.settings.norms_card_lines
            messages = analysis.norms_messages(plan.prompt, reply, written, plan.passages, norms, others, lines)
            shown: dict[str, Any] | None = protocol.status(Step.NORMS, "Spiego le norme usate")
            data: dict[str, Any] = {}
            schema = analysis.norms_schema(norms, others, lines)
            limit = analysis.norms_max_tokens(norms, others, lines)
            for attempt in range(2):
                data = {}
                async with aclosing(self._json(run, messages, schema, limit, data,
                                               shown, phase=Phase.NORMS)) as events:
                    async for event in events:
                        yield event
                if attempt or not (note := analysis.norms_errors(data)):
                    break
                metrics.norms_rewritten = True
                messages = [*messages, {"role": "assistant", "content": json.dumps(data, ensure_ascii=False)},
                            {"role": "user", "content": note}]
                shown = protocol.status(Step.TERMS_RECHECK, "Ricontrollo il calcolo dei termini")
            props = analysis.norms_props(norms, others, data, lines)
            if props:
                metrics.norms = len(props["norms"])
                yield protocol.ui(Component.NORMS, props)
        except _PHASE_FAILURES:
            logging.getLogger(__name__).exception("norms explanation failed")
            metrics.norms = "failed"
