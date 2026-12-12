"""One evidence review for text about to enter an act or a final chat reply."""

from __future__ import annotations

import asyncio
import hashlib

from ..casefile.coverage import attests_full_review, verdict
from ..casefile.fascicolo import Store
from ..casefile.provenance import (
    ClaimResult,
    ClaimStatus,
    consultation_evidence,
    literal_quotes,
    needs_pages,
    page_evidence,
    validate_claims,
)
from ..kit.evidence import EvidencePack, Origin
from ..legal.library import Library
from ..legal.temporal import requested_date
from .checks import apply, text_of, titles, writes, written_text
from .runstate import Plan, RunState, read_in_sources


async def review_claims(text: str, plan: Plan, state: RunState, store: Store,
                        library: Library | None) -> list[ClaimResult]:
    state.evidence_audit = {}
    evidence = ()
    if needs_pages(text):
        pages = await asyncio.to_thread(store.cited_pages, plan.session_id, text) if plan.doc_names else []
        evidence = page_evidence(pages, plan.internal, plan.precedents, plan.ocr_docs,
                                 scope=plan.session_id, source_ids=plan.source_ids)
    try:
        as_of = requested_date(plan.request) or requested_date(plan.conversation)
    except ValueError as exc:
        if library is not None and library.available and await asyncio.to_thread(library.citations, text):
            return [ClaimResult(text, Origin.LEGAL_AUTHORITY, ClaimStatus.UNSUPPORTED,
                                f"Data di vigenza da chiarire: {exc}")]
        as_of, library = None, None
    sources = read_in_sources(plan, state)
    own = [*titles([plan.document, *(c.args for c in writes(state.calls))]), written_text(state.calls)]
    left = text_of(apply(plan.document, state.calls)) if writes(state.calls) else ""
    # Every name a document of the request goes by: one cited at a page it does not have loads no page.
    names = {name: number for number, name in plan.doc_names.items()} | plan.aliases
    results = await asyncio.to_thread(validate_claims, text, sources,
                                      evidence, library, names, as_of, state.case_file, own, left)
    if plan.doc_names:
        initial = consultation_evidence(plan.passages, plan.doc_names, plan.internal, plan.precedents,
                                        attachment=True, ocr=plan.ocr_docs,
                                        scope=plan.session_id, source_ids=plan.source_ids)
        supplied: dict[tuple[int, int], list[str]] = {}
        for source in (*initial, *state.consulted):
            if source.document is not None and source.page is not None:
                supplied.setdefault((source.document, source.page), []).append(source.text)
        if supplied:
            await asyncio.to_thread(store.record_delivery, plan.session_id, supplied)
        if attests_full_review(text):
            complete, missing = await asyncio.to_thread(store.review_coverage, plan.session_id, supplied)
            results.extend(verdict(text, complete, missing))
    state.evidence_audit = await asyncio.to_thread(_audit, text, sources, evidence, library, as_of, results, plan.session_id)
    return results


def _audit(text, sources, evidence, library, as_of, results, scope) -> dict:
    from ..legal.evidence import article_evidence

    legal = []
    if library is not None and library.available:
        for ref in library.citations(text):
            if source := article_evidence(library, ref.act, ref.num, as_of):
                legal.append(source)
    pack = EvidencePack((*sources.items, *evidence, *legal), scope)
    claims = []
    for result in results:
        citations, unresolved = [], []
        for source_id in result.source_ids:
            source = pack.sources.get(source_id)
            if source is None:
                unresolved.append(source_id)
                continue
            quotes = [q for q in literal_quotes(result.claim) if source.text.count(q) == 1]
            if quotes:
                citations.extend(pack.quote(source_id, q).id for q in quotes)
            elif source.text:
                citations.append(pack.cite(source_id, 0, len(source.text)).id)
        claims.append({'claim': result.claim, 'status': result.status, 'source_ids': list(result.source_ids),
                       'citation_ids': citations, 'unresolved_ids': unresolved,
                       'semantic_verdict': 'not_evaluated'})
    return {'reviewed_text_sha256': hashlib.sha256(text.encode()).hexdigest(), 'claims': claims,
            'pack': pack.record(), 'legal_qualification': False}

