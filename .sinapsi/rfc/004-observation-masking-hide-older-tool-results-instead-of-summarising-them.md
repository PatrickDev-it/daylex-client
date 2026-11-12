# RFC 004 — Observation masking: hide older tool results instead of summarising them

> Status: **REJECTED** (measured 2026-10-27) · Classification: **LTS REQUIRED**

## Release criterion
Runtime, on long_precedent_e2e (the eval where the slot fills and `admission.fit` shrinks older tool
results): memo checks stay at production's level (22/22 on 2026-10-27), wall time and prefill do not grow,
and no new refusal kind appears. Measured on the staging API beside production, then deployed.

## Context
When a step does not fit its slot, `admission.fit` shrinks, in order, passages, the matrix, then older tool
results via `context.summary_only`: the first 300 characters of the result's summary plus the note
"risultato completo omesso per risparmiare contesto: se ti serve, rileggilo". That note invites the model to
call the same reading tool again, which re-fills the slot it was trying to free, and the 300 kept characters
are an arbitrary cut of a page, not a summary. rfc/001 V7 (evicting old tool messages altogether) was
rejected: memo checks fell to 27/33, because the model lost track of what it had already asked.
The Complexity Trap (arXiv 2508.21433) reports that masking old observations (keep the call, hide its
output) matches LLM summarisation on agent benchmarks at a fraction of the cost.

## Proposal
`context.hidden(content)` replaces `summary_only`: an older tool result, when the slot is short, becomes
`{"ok": <as before>, "nascosto": "risultato di un passo precedente, nascosto per spazio"}`. The tool call and
its message stay (unlike V7), so the model still sees what it asked and whether it worked; nothing invites
a re-read. `is_hidden` makes the step idempotent. Only the shrink step changes: when it triggers is
untouched. `RunMetrics.hidden` logs how many results were hidden at the fullest step (runs.jsonl "hidden").

## Alternatives
- Keep `summary_only` but drop the "rileggilo" note: still keeps an arbitrary 300-char cut.
- LLM summary of each old result: an extra structured call per step on a shared GPU.
- V7 eviction: measured and rejected (rfc/001).

## Measurement (2026-10-27, staging cb28e5ee5a8a vs production c0b0c1fe2bb9)
| | runs | memo checks | steps | prompt tokens (sum) | wall s |
|---|---|---|---|---|---|
| production (summary_only) | 2 | 22/22 | 5, 4 | 86k, 76k | 709, 747 |
| staging, masking fired (hidden 9/4/10) | 3 | 33/33 | 12, 7, 12 | 144k, 87k, 158k | 754, 730, 983 |
| staging, masking never fired | 3 | 7+7+7 /33 | 1, 2, 12 | 23k, 35k, 142k | 491, 435, 274 |

Where masking acted, quality held but the model took 1.5–3× the steps and up to 2× the prompt tokens,
two of three runs ending on step_limit/partial: without the result it searched again for what it had read.
The criterion's "no wall/prefill growth" fails. The three failures ran with masking inert (code identical
to production) under 4 concurrent runs: model variance under load (1-2 step memo-in-chat, one 12-step
loop), recorded as a production risk to watch in runs.jsonl, not attributed to this change.

## Decision
Rejected. `summary_only` stays; local tree reverted to production (57 source files hash-identical).
Masking hides *what* was read, and a legal memo needs the read text: the model compensates by re-reading.
A future attempt should keep the content the memo cites (e.g. quoted passages) rather than hide it whole.

## Consequences
- None in production. The staging measurement (runs.jsonl `hidden`) existed only on staging.
