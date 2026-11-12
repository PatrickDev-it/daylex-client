# ADR 002 — P1 common provenance review and observational semantic audit

Status: ACCEPTED · Implements rfc/013 · 2026-11-02

## Decision

Use one source_review.review_claims service for document writes and final
chat replies. Keep exact page/value/quotation failures as bounded correction
requests. OCR discrepancies remain UNKNOWN. Detect strict source conflicts
as an attribution reminder; OCR conflicts are explicitly uncertain.
Central citation conventions name the primary source, not the RAG engine.
Pure document reading avoids an unrelated topical legal search.

The whole-sentence judge has off/shadow modes, default off. It samples at
most three sentences and logs aggregate verdicts, quote validity and cost.
It never blocks or rewrites. Include user facts, the open document, case
passages and law as distinct source roles. A failed audit cannot fail a run.

Evidence: 405 tests and Ruff pass. Four paired P0/P1 scenarios score 31/31
on both versions; P1 with shadow takes 298 s versus 233 s. Four audit calls
cost 18.4 s. The final conflict canary detects one OCR-involved conflict,
cites both sources and does not pick a winner. Public API smoke passes 5/5.
The final legal opinion still adds unsupported contract type and certainty;
automatic checks therefore do not certify semantic entailment. The final
shadow canary also produces one nonliteral evidence quote.

Reject a hard semantic gate until independently adjudicated evaluation
measures false blocks, factual fidelity and order sensitivity. The prior
pilot reached only 90% label agreement and changed verdicts with order.

Production source is 849a0dae8234; API/model active, shadow off. Deployment
retains the previous package directory and restores it on startup failure.
No public protocol or stored case-file schema migration is introduced.
Streaming chat may show a sentence before a corrective followup; absolute
first-output prevention would require a separately evaluated buffering change.
