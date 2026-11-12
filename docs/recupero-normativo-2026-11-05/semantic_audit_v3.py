"""Bounded, observational whole-sentence audit; it never changes an answer or an act."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any

from .checks import text_of, written_text
from .llm import LlmError
from .provenance import Origin, claim_sentences, classify_claim
from .runstate import Run
from .scheduler import Scheduler
from .semantic_review import LABELS, SYSTEM, prompt, schema, validate

MAX_CLAIMS = 3
MAX_SOURCE_CHARS = 6000
MAX_CLAIM_CHARS = 1200
MAX_TOKENS = 640


def sample(text: str, run: Run) -> tuple[list[str], dict[str, str]]:
    """Source-first and fixed-size; select only sentences about the case or law."""
    plan = run.plan
    sources = {label: content[:budget] for label, content, budget in (
        ("richiesta", plan.prompt, 1200), ("documento", text_of(plan.document), 800),
        ("allegati", plan.passages, 2800), ("normativa", plan.sources, 1200),
    ) if content}
    def relevant(body: str) -> list[str]:
        # Cutting a sentence can drop its exception or negation and turn the judge's task into a different claim.
        return [s for s in claim_sentences(body) if len(s) <= MAX_CLAIM_CHARS
                and classify_claim(s) in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)]

    act = relevant(written_text(run.state.calls))
    reply = relevant(text)
    claims = [*act[:2], *reply[:MAX_CLAIMS - min(2, len(act))]]
    return claims, sources


async def observe(scheduler: Scheduler, run: Run, reply: str) -> AsyncIterator[dict[str, Any]]:
    """Only aggregate verdict counts and time; failures are counted and never obstruct the main run."""
    claims, sources = sample(reply, run)
    eligible = sum(classify_claim(s) in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)
                   for s in claim_sentences(written_text(run.state.calls)) + claim_sentences(reply))
    if not claims or not sources:
        run.metrics.semantic_audit = {"sampled": 0, 'notSampled': eligible}
        return
    counts = {label: 0 for label in LABELS}
    counts.update({"sampled": len(claims), 'notSampled': max(0, eligible - len(claims)),
                   "invalidQuotes": 0, "invalidRows": 0, "invalid": 0, "qualified": False})
    started = time.monotonic()
    try:
        async with aclosing(scheduler.structured(
                [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt(claims, sources)}],
                schema(claims, sources), MAX_TOKENS, run.metrics, sampling={"temperature": 0, "top_p": 1})) as events:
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
