"""Bounded, observational whole-sentence audit; it never changes an answer or an act."""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from ..casefile.provenance import claim_sentences, classify_claim
from ..kit.evidence import Origin
from ..kit.llm import LlmError
from .checks import apply, writes
from .critique import located
from .runstate import Phase, Run, read_in_sources
from .scheduler import Scheduler
from .semantic_review import LABELS, SCHEMA, SYSTEM, prompt, validate

MAX_CLAIMS = 3
MAX_SOURCE_CHARS = 48000
MAX_CLAIM_CHARS = 1200
MAX_TOKENS = 640


@dataclass(frozen=True)
class SourcePacket:
    sources: dict[str, str]
    descriptions: dict[str, str]
    identities: dict[str, str]
    total_chars: int
    total_sources: int
    complete: bool


def source_packet(run: Run) -> SourcePacket:
    """Use the same evidence ledger as deterministic review, without deleting exceptions or conflicts."""
    entries = {e.source_id: e for e in read_in_sources(run.plan, run.state).items}
    total = sum(len(e.text) for e in entries.values())
    complete = total <= MAX_SOURCE_CHARS and all(not e.scope or e.scope == run.plan.session_id
                                                for e in entries.values())
    selected = tuple(entries.values()) if complete else ()
    sources = {f's{i}': e.text for i, e in enumerate(selected)}
    descriptions = {f's{i}': f'{e.origin} | {e.name} | p. {e.page} | voce: {e.voice} | '
                    f'data del testo: {e.effective_on} | trascrizione incerta: {e.uncertain}'
                    for i, e in enumerate(selected)}
    return SourcePacket(sources, descriptions, {f's{i}': e.source_id for i, e in enumerate(selected)},
                        total, len(entries), complete)


def _claims(text: str, run: Run) -> tuple[list[str], int]:
    def document_claims(document):
        return [sentence for _, _, block in located(document) for sentence in claim_sentences(block)]

    added = []
    applied = writes(run.state.calls)
    if applied:
        before = Counter() if any(c.name == "create_document" for c in applied) else Counter(document_claims(run.plan.document))
        for sentence in document_claims(apply(run.plan.document, run.state.calls)):
            if before[sentence]:
                before[sentence] -= 1
            else:
                added.append(sentence)
    eligible = [[s for s in rows if classify_claim(s) in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)]
                for rows in (added, claim_sentences(text))]
    act, reply = ([s for s in rows if len(s) <= MAX_CLAIM_CHARS] for rows in eligible)
    return [*act[:2], *reply[:MAX_CLAIMS - min(2, len(act))]], sum(map(len, eligible))


def sample(text: str, run: Run) -> tuple[list[str], dict[str, str]]:
    """Bound the number of complete claims; an incomplete evidence packet authorizes no verdict."""
    return _claims(text, run)[0], source_packet(run).sources


async def observe(scheduler: Scheduler, run: Run, reply: str) -> AsyncIterator[dict[str, Any]]:
    """Only aggregate verdict counts and time; failures are counted and never obstruct the main run."""
    packet = source_packet(run)
    claims, eligible = _claims(reply, run)
    sources = packet.sources
    if not claims or not sources:
        run.metrics.semantic_audit = {"sampled": 0, 'notSampled': eligible,
                                      'evidenceComplete': packet.complete,
                                      'sourceChars': packet.total_chars, 'sourceCount': packet.total_sources,
                                      'skippedEvidence': int(not packet.complete), 'qualified': False}
        return
    counts = {label: 0 for label in LABELS}
    counts.update({"sampled": len(claims), 'notSampled': max(0, eligible - len(claims)),
                   "invalidQuotes": 0, "invalidRows": 0, "invalid": 0, "qualified": False,
                   'evidenceComplete': packet.complete, 'sourceChars': packet.total_chars,
                   'sourceCount': packet.total_sources})
    started = time.monotonic()
    try:
        async with aclosing(scheduler.structured(
                [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt(
                    claims, sources, descriptions=packet.descriptions)}],
                SCHEMA, MAX_TOKENS, run.metrics, sampling={"temperature": 0, "top_p": 1},
                phase=Phase.AUDIT)) as events:
            async for event in events:
                if event.get("type") != "json":
                    yield event
                    continue
                labels, errors = validate(event["data"], claims, sources)
                for label in labels:
                    counts[label] += 1
                for key, value in errors.items():
                    counts[key] += value
    except (LlmError, OSError, ValueError, KeyError, TypeError):
        logging.getLogger(__name__).exception("semantic shadow audit failed")
        counts["failed"] = 1
    counts["latencyMs"] = round((time.monotonic() - started) * 1000)
    run.metrics.semantic_audit = counts
