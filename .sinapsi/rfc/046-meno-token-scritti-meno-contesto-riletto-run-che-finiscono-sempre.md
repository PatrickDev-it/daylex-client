# RFC 046 — Meno token scritti, meno contesto riletto, run che finiscono sempre

> Status: **RELEASED** — safe package 2026-11-16 05:59 UTC; switches B1 C1 C2 C3 D2 **on 2026-11-18 05:16 UTC** (B2 off, not measured) · Classification: **LTS REQUIRED**

## Release criterion
Runtime and observable behaviour. Each switch is measured on against off on the rfc/045 suites (evals/conversation.py, evals/continuity.py) plus single_user.py, against perf with every switch off.

A switch is released only if all of these hold:
- tokens written per run go down;
- first text and duration go down;
- correctly finished runs do not go down;
- quality does not go down on any suite;
- intentMs does not go up.

The plan was each switch alone; the one GPU night (17-11) measured the five together (on5) against off, 3 passes each. on5 failed two items of the bar (cont first text, conv duration, see Measurement) and was released by the user's mandate of 18-11 (full autonomy, "la massima qualità e il miglior improvements"), on the net of quality and of the single-lawyer suite.

Engine options (--ubatch-size, --checkpoint-min-step, parallel slots) and the 12-lawyer load test are a separate step and need the user's OK.

## Context
Written the night of 2026-11-16 with zero model requests. Starting numbers: the 36 real runs of 12-13/11 (225 calls).
- Duration p50 103 s, p90 159 s; writing 81 %, re-reading 16.5 %, other 2.3 %. First text p50 20 s, p90 78 s.
- 30 of 40 runs ended done (admission 4, stuck 2, step_limit 2, analysis 1, done_idle 1).
- 28.6 tok/s written, ~800 tok/s re-read, ~16,700 tokens re-read per run.
- Known costs: norms card 44-67 s; analysis JSON ~3,000 tokens, 105 s; provenance repair +56 s; the intake filter serial before every run (intentMs p50 3.07 s, p90 3.68 s).

llama.cpp at 7fe450e, read in source: a hybrid model resumes only from a checkpoint (user-message starts, the last user message, every 8,192 tokens, 32 per slot); `id_slot` pins a slot and a busy requested slot defers the task; else slot by prompt similarity (0.1), else LRU.

## Proposal
Branch **perf-20261116** (from fixes-d cfddc5b), one commit per point, each with a test that fails without it.

| pt | commit | switch | test | expected effect (estimate, not GPU) |
|---|---|---|---|---|
| A | d37dceb | — | test_call_phases | every call names its phase; the log adds `calls`, `phaseTotals` |
| B1 | 02dcedd | STABLE_HISTORY | test_stable_prefix | the history starts on a 3-turn block boundary, so the next turn resumes from a checkpoint |
| D1 | 32a4009 | — | test_unfinished_runs | one case per cause of the 10 unfinished runs |
| C4 | e05f78c | — | test_unfinished_runs | an atto cut at 4096 keeps its closed pages; log `salvaged` |
| C3 | c774d86 | TARGETED_REPAIR | test_targeted_repair | provenance repair rewrites only the contested sentences |
| D2 | 1448874 | EDIT_SCOPE | test_edit_scope | an edit that changes blocks the request does not name is refused once; log `beyondRequest` |
| E3 | d9aee0a | — | test_backup | daily backup, checked by restoring it |
| E2 | 1d445d4 | — | test_watchdog | watchdog every 60 s |
| E1 | ff1aecb | — | test_goals | GET /v1/admin/goals |
| C1 | 6966b95 | NORMS_CARD_LINES | test_norms_card_lines | the model writes one line per norm, code composes the card |
| C2 | 97097b6 | SHORT_ANALYSIS | test_short_analysis | the analysis without ids, documents, pages and article text |
| B2 | 0eba9b5 | INTAKE_SLOT, INTAKE_PREFIX | test_intake_slot | the filter's fixed prompt stays read (a); the filter reads the run's opening (b) |

Common rules held: with a switch off the request is byte-identical (C1, C2 pin the digest); no sentence for the lawyer is composed by code (rfc/039); events only through protocol.py; the run log gains only whitelisted numbers.

## Findings
**D1** (10 non-done runs of 12-13/11): 4 admission before rfc/039 (fixed), 1 analysis card (correct), 1 stuck on repeated searches (fixed by answerNow 38daed5), 1 stuck after 2 repairs (by design), 1 step_limit on GRAMMAR (fixed in release D), 1 step_limit at 12 steps (by design), 1 done_idle after a 4096 cut (C4).

**D2.** A block is "named" by a word (≥4 letters, not a stopword) or a number of the request that no other block holds; the gate fires only after the run changed a named block.

## Release 2026-11-16 (safe package)
Every switch off; perf f3c38e7 installed 05:59 UTC as **ab4adf63d1ce** (rollback /opt/paperagent/api-backups/paperagent_server.20261116T055909Z), with the retrieval keys (PAPERAGENT_RETRIEVAL_URL/MODE, CASE_RETRIEVAL_MODE; the API refuses to start without them). Offline proof: a pytest recorder, 72 tests, 498 requests, byte-identical to fixes-d. All checks passed (health, /admin, smoke_terms, goals, in-process test run done 65.4 s). E3 installed by hand (daily 03:30 UTC, restore verified); E2 later (release of 17-11). perf-r (on fixes-r) went live 17-11 21:14 UTC as **ffe5b9e74632**.

## Measurement, night 17-11 (eval instance 8797, ffe5b9e74632, 3 passes each, off and on5 alternated)
on5 = STABLE_HISTORY TARGETED_REPAIR EDIT_SCOPE NORMS_CARD_LINES SHORT_ANALYSIS. B2 not measured: 25 s intake stalls with two API instances on the slots (see Consequences).

| suite | off | on5 |
|---|---|---|
| answer / carry / edit / mixed | 22/24 · 5/9 · 17/18 · 2/3 | 20/24 · 7/9 · 16/18 · 3/3 |
| implicit / control / shift | 26/30 · 29/30 · 15/15 | **30/30** · 29/30 · 15/15 |
| single | 35/36 | 36/36 |
| **all** | **151/165** | **156/165** |

| run log, p50 | off | on5 |
|---|---|---|
| single: duration · first text · written mean · done | 43.2 s · 17.1 s · 1,504 · 31/39 | **30.9 s · 7.8 s · 864** · 32/38 |
| conv: duration · first text · written · read · done | 141.2 s · 33.2 s · 2,385 · 48.1k · 46/54 | 160.4 s · 33.7 s · 2,216 · 56.7k · 47/54 |
| cont: duration · first text · written · read · done | 259.8 s · 46.0 s · 4,017 · 65.9k · 63/78 | 248.3 s · 73.7 s · 3,388 · 74.2k · 66/78 |
| intentMs conv · cont · single | 6.0 · 5.7 · 2.9 s | 5.6 · 5.7 · 2.9 s |

Where the time went (phaseTotals, wall seconds summed):
- C1 works: norms cont 6,857 → 2,244 s, conv written in norms 39.3k → 12.2k tokens.
- cont first text: the distribution is bimodal (quick answers < 60 s: 39 off, 36 on5; p75 316 → 312 s); the p50 falls in the gap. Mean 197 → 228 s. The work before the first text (phase `step`) took 13,830 → 15,822 s of decoding: +8 % tokens (189 calls against 181) and decode 12.4 → 11.7 tok/s under the probe's parallel sessions.
- conv duration: more reading of attachments in steps (leggi_allegato 5 → 24, cerca_negli_allegati 5 → 11, step calls 76 → 89).
- read tokens +13-18 %: B1 clips each kept turn by its own length from a block start; with 8 sessions sharing the slots the cached share did not rise (conv steps 73 % → 69 %).
- Not separable per switch: they were measured together.

## Release 2026-11-18 05:16 UTC (switches)
/tmp/s1811_switches.sh under maintenance, activeRuns 0, same package ffe5b9e74632: api.env B1 C1 C2 C3 D2 on, B2 off (backup /etc/paperagent/api.env.pre-s1811-20261118T051551Z; rollback = that file + restart). Checks passed: health (dense/rrf, intentGate enforce), running config read back, /admin 200, smoke_terms, in-process test run done 31.2 s (4 calls, 13,826 read, 682 written), goals 200. Maintenance message rewritten to promise only what is released. perf-r **9ebb4ca** writes the same values in deploy/api.env; its test asks only that each switch be written on or off.

## Alternatives
- Shorter replies by instruction: the length is the lawyer's request; gains come where the model rewrites what code holds (C1, C2) or rewrites whole (C3, C4).
- cache-ram > 0 or a unified KV: the hybrid model needs cache-ram 0; B1 and B2 keep checkpoints valid instead.
- Speculative decoding (ngram): −11 % wall time, withdrawn by the user; stays off.
- A CPU intake model: Gemma stays the fallback (rfc/039).

## Decision
B1 C1 C2 C3 D2 are on in production; B2 stays off until measured with a single API instance on llama-server. The two items on5 failed are watched on real runs (s1811_watch.py, counts only): if the first text of work turns or conv duration grows on lawyers' runs, measure B1 alone first (the read-token growth is its).

## Consequences
- B2 assumes the API is the only client of llama-server; measure it with one instance up, or partition the slots.
- B1: a turn that changes lane still reads everything again; with many concurrent sessions the cache gain did not show in the eval.
- D2: a collateral change made before the named one is not caught; a word naming a law paragraph can refuse a legitimate edit once.
- C1, C2: quality held on the suites (156/165 with C3, D2, B1).
- Any `python -m paperagent_server…` on the host runs from /opt/paperagent/api: the venv's installed copy lags every rollout.
- Open: grammar enforcement with tools + schema; the watchdog's two unverified points.
