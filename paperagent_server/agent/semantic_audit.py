"""Bounded, observational whole-sentence audit; it never changes an answer or an act."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from ..casefile.provenance import claim_sentences, classify_claim
from ..kit.evidence import Origin
from ..kit.llm import LlmError
from .checks import written_text
from .runstate import Phase, Run, read_in_sources
from .scheduler import Scheduler
from .semantic_review import LABELS, SCHEMA, SYSTEM, prompt, validate

MAX_CLAIMS = 3
MAX_SOURCE_CHARS = 48000  # initial plus consulted evidence; Scheduler also checks the actual token budget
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


def _claims(text: str, run: Run) -> list[str]:
    def relevant(body: str) -> list[str]:
        # Cutting a sentence can drop its exception or negation and turn the judge's task into a different claim.
        return [s for s in claim_sentences(body) if len(s) <= MAX_CLAIM_CHARS
                and classify_claim(s) in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)]

    act = relevant(written_text(run.state.calls))
    reply = relevant(text)
    return [*act[:2], *reply[:MAX_CLAIMS - min(2, len(act))]]


def sample(text: str, run: Run) -> tuple[list[str], dict[str, str]]:
    """Bound the number of complete claims; an incomplete evidence packet authorizes no verdict."""
    return _claims(text, run), source_packet(run).sources


async def observe(scheduler: Scheduler, run: Run, reply: str) -> AsyncIterator[dict[str, Any]]:
    """Only aggregate verdict counts and time; failures are counted and never obstruct the main run."""
    packet = source_packet(run)
    claims, sources = _claims(reply, run), packet.sources
    eligible = sum(classify_claim(s) in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)
                   for s in claim_sentences(written_text(run.state.calls)) + claim_sentences(reply))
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
