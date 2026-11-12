# RFC 001 — Consultations sized to the room left, not reserved at their cap

> Status: **ACCEPTED** (deployed 2026-10-27, /health source `0f22ab6e323e`) · Classification: **LTS REQUIRED**

## Release criterion
Observable behaviour. The protocol, the tools and the app are unchanged. The server changes in four places: which tools it
offers the model, when it refuses a consultation, how long a consultation's answer may be, and when a run that keeps
re-sending a refused call stops.

## Context
Lawyers report that the model "is never sure": it re-reads attachments and context it already holds. Measured on the
eval fixtures (2026-10-26, Qwen3.8-27B IQ3_XXS, 8×16k):
- Simple follow-ups with the app's history make 0 consultations in every variant. The re-reading happens only in heavy
  turns (drafting, long precedents), where the slot fills.
- `consult_room` is computed once per run. The gate reserved each consultation at its cap (`CONSULT_CHARS`: 7800 /
  5600 / 4500 chars) even though most answers are much shorter.
- So once less than one cap was left, every consultation was refused, while the tools stayed in the list. In
  `long_precedent_e2e` (V0b), 11 of 11 consultations were refused. Each refusal cost one step and told the model "you
  lack something", which is the hesitation the lawyers see.

## Proposal
One owner, `RunState`, with one constant `CONSULT_MIN = 1500` (chars, the shortest answer worth a call):
- `consult_left()` is room minus chars already read (None means no limit). `can_consult(n)` is true when `n` answers
  fit at `CONSULT_MIN` each. `consult_budget(b)` is `max(CONSULT_MIN // 2, min(b, left))`.
- Scheduler: offer `WRITING_TOOLS` when `not can_consult()`, as when `consult_closed`.
- Gate: admit the k-th consultation of a message while `can_consult(k)`. The refusal text is unchanged.
- Dispatch: compact the answer to `consult_budget(tool_result_budget_chars)`, so it is clipped rather than refused.
- `CONSULT_CHARS` is removed: it has no reader left.
- Loop stop (found by the confirmation): `gates.FINAL` = the gates without a budget, minus IDLE. A step whose calls are
  all the previous step's FINAL refusals, same call and same message, counts in `RunState.looped`. At `MAX_REPEATS`
  the run ends STUCK, as REPEAT already did for calls the app ran. Budgeted gates are excluded: a draft re-sent until
  its review budget is spent still goes through.

## Alternatives
Screening, long_precedent ×5 (33 checks) and fascicolo_e2e (42 facts), against V0 as deployed:
- **V4 hide+clip (chosen):** 33/33 memo checks and 0 wasted consultations. Wall 728 s vs 918 s (−21 %). Facts 41/42;
  the miss is the fixture's 2024 deadline, now past.
- **V7 evict** (drop "rileggilo" notes and old results): 27/33. The model lost passages it needed. Rejected.
- **V5 "you already have it" notes:** 29/33. It discourages necessary calls too, as When2Tool (arXiv 2605.09252)
  reports. Rejected.
- **V8 all combined:** 28/33, 38/42 facts, 3 step-limit runs. Rejected.
- **V2 system-prompt OCR wording:** 11/15 follow-ups still hedge. The hedge came from the card note: rfc/002.
- **Raising the caps or MAX_READS:** moves the wall but keeps a tool that is offered and then refused.

## Confirmation (2026-10-27, two repeats per arm)
- Long memo checks: C0 95/110 (4/10 runs pass) → C4 101/110 (7/10). Mean wall ~1240 s → ~1066 s (−14 %).
- Consultations attempted/refused: C0 28/28 → C4 0/0.
- Fascicolo facts: C0 126/126 → C4 121/126. The 5 missing are one turn: the model said the 22/04/2024 opposition
  deadline had passed as of 27/10/2026 and did not draft. Correct behaviour; the fixture's date drifted.
- New failure: 2 of 10 C4 long runs sent one identical insert_block 12 times, each refused no_document, to the step
  limit. REPEAT saw only the calls the app ran. Production could already hit it after `consult_closed`. Hence the
  loop stop above.

## Decision
V4 plus the loop stop, deployed. Checks and speed improve; the facts miss is fixture drift, not a regression.

## Consequences
- Rollback: restore dispatch, gates, runs, runstate and scheduler .py from /opt/paperagent/backup/v4-20261026-2327,
  reinstall, and restart paperagent-api only.
- Risk: a clipped answer can end mid-passage. The existing `_CLIPPED` marker says so, and a narrower page range is
  still possible while room is left.
- Tests that would prove this wrong, in `tests/test_runs.py`:
  - `test_the_consulting_tools_leave_the_list_when_no_answer_fits`;
  - `test_a_consultation_is_let_through_while_its_shortest_answer_fits_the_slot`;
  - `test_a_call_a_gate_keeps_refusing_stops_the_run`;
  - `test_a_refused_call_that_changes_is_not_a_loop`.
- Follow-ups, each its own decision:
  - the OCR card note is done (rfc/002);
  - KV-cache-friendly order (the case file is re-prefilled each turn, ~4–5 s);
  - the 5.6k fixed overhead;
  - fewer forced post-reply verification passes;
  - the fascicolo fixture's dates, relative to today.
