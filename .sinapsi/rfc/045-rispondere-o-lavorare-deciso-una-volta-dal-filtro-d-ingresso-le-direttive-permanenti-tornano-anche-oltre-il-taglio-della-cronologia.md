# RFC 045 — Rispondere o lavorare, deciso una volta dal filtro d'ingresso; le direttive permanenti tornano anche oltre il taglio della cronologia

> Status: **PROPOSED** · Classification: **LTS REQUIRED**

## Release criterion
Observable behaviour. On the same night, the same eval instance and the same parallelism (3), the candidate is compared with 080cddf on two suites:
- evals/conversation.py: answer, carry, edit and mixed cases.
- evals/continuity.py: implicit, controls and shifts.

The candidate is released only if:
- carry rises;
- answer, edit and mixed do not fall;
- continuity holds (implicit ≥ 28/30, shifts 15/15);
- intentMs p50 does not rise by more than 1 s.

## Context
The request came from the user on 2026-11-14, during a maintenance window that runs until Monday 08:45. The agent must tell apart a lawyer who wants an explanation, a brainstorm or a read from one who wants work done. It must answer in conversation, list things properly, keep track of what was asked, and not lose the head of the conversation.

Measured on 080cddf, from code and production data:
- **Most runs are answers.** Of 40 real runs since 15 October, 31 (78%) wrote nothing.
- **A regex on the literal prompt chooses the mode, in three places** (admission, plan `reading`, READ_ONLY gate). It sends "che ne pensi", "elenca gli articoli citati", "brainstorming" to the write workflow, pushes "fammi l'elenco … qui in chat" into a document, and refuses "riassumi la sentenza nel documento".
- **The history trim drops standing directives.** It keeps 10,000 characters, newest first: in history C (18 turns, 20,284 characters) "difensore avv. Marchetti" and "«Con osservanza»" are gone; CTU survives only because a later reply repeats it.
- **The intake filter read 4,000 characters of the lawyer's turns**; one pasted page used it up. The filter (rfc/039, rfc/043) is already the "small model that first produces a JSON" the user asked for.

Research (agents' reports): automatic mode inference lives in the main model; small prompted routers are weak (Arch-Router base 20.7%); schema-constrained classification keeps quality; output turn indices and quote verbatim in code; recap is the best drift remedy (Laban 2025); a summary that drops a constraint violates it in 38% of cases; to-do lists sit at the end of the context.

## Proposal
1. **The filter schema gains two fields** (~10 output tokens): `deliver` (`chat` | `document`, in doubt `document`) and `standing` (up to 3 lawyer turns with directives that apply to the current work).
2. **One decision per run.** `workflow.reading(request, chat)`: the filter's answer, else the regex; "non modificare" stays the lawyer's rule. The plan carries it to system prompt, tools, READ_ONLY gate and `_in_writing`.
3. **Directives come back verbatim after the request** (STANDING_MARKER next to RECALLED_MARKER). A turn named in both lists is quoted once, as a directive (c2631d9).
4. **The filter reads more turns**: 2 newest up to 1,500 characters, older ones head and end at 240, within 6,000.
5. **The run log only counts**: `chat`, `standingTurns`, `resolvedTurns`.

Branch rfc045-conversation: 21e2b1c (the proposal), c2631d9 (directive quoted once), 723b941 (an order to proceed on a line discussed before is a document). Independent fixes, each with a test that fails without it, moved to branch fixes-d and released (see Decision): fac656f, 44c7993, 7de917b + 550315a, 301483b + 6e4ed31, f7b5854, 39ec7d3 (terms: "Data della ripresa: 3 ottobre 2025.\n\nRelata di notifica…" gave deadline 12/11/2025 instead of 14/12/2026), c689032 (provenance: the server's OGGI is not an invented date). 2de1bc5 (several corrections in one message) was measured as candidate B and reverted (18dbad6).

## Measurements (2026-11-15, eval 8797, PARALLEL 3, 3 reps)
| suite | 080cddf | A (21e2b1c + fixes) | B (A + 2de1bc5) | C (A + c2631d9, 723b941, 39ec7d3, c689032) | D (080cddf + the 9 fixes) |
|---|---|---|---|---|---|
| answer | 23/24 | 23/24 | — | 23/24 | 23/24 |
| carry | 5/9 (8, 5, 5) | 5/9 (7, 5, 4) | — | 6/9 (8, 6, 6) | 5/9 (8, 5, 5) |
| edit | 17/18, 39.1 s | 18/18, 44.1 s | 14/18, 63.1 s | 15/18, 30.0 s | 14/18, 33.3 s |
| edit, same hour (23:36) | 16/18 | — | — | — | 16/18 |
| mixed | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 |
| implicit | 26/30 | 24/30 | — | 26/30 | 27/30 |
| control | 30/30 | 29/30 | — | 29/30 | 29/30 |
| shift | 14/15 | 15/15 | — | 15/15 | 15/15 |
| intentMs p50 | 5.6 s | 5.6–6.0 s | — | 5.4–6.1 s | — |

- B: E_2 still made 3 calls; no gain, edit fell. Reverted.
- C: `standingTurns` > 0 in 21 runs (A: 0).
- E_3 ("aggiungi alla tabella l'acconto del 60%…") decides every edit gap: 0/3 in B, C and D, 3/3 in A, 2/3 then 1/3 on 080cddf. It fails the same three ways on 080cddf in the same hour: a clarifying question with wrong arithmetic, the introductory paragraph rewritten unasked, the date written 15/04/2025. A production behaviour, not a candidate's — open.
- A_i2 ("ok procedi con quello che ti ho detto" after a hypothesis posed as a question): 0/3 in A and C, `chat` = 1 in all. 723b941 was checked with a probe that omitted the catalogue and the case-file samples (0/43 wrong). The exact message, dumped on the eval instance and replayed at temperature 0: `chat` with the LLM idle, `document` 8/8 with three runs in flight. The case sits on the decision boundary and batch numerics move it; a prompt sentence does not make it robust. A probe is valid only on the message the server builds, under the load of the measure.

reply_provenance diag (45 send-backs, eval-only log): wrong page locators with the right fact (the eval's .txt carries "Pagina N." headings the store does not page by), dates derived by the model (+20/+30 days, +10 years; the "20 giorni" was itself wrong — the true term is 40), today's date (fixed), the lawyer's thesis paraphrased in «» beside an article, and genuine arithmetic errors. The check is kept strict on derived dates: it stopped a wrong deadline.

## Alternatives
- **A post-run ledger** (to-do list plus head and end), cached by history hash: a new storage format and an extra call per run; postponed until indices are shown not to be enough.
- **A separate CPU classifier (Gemma)**: weak untuned; stays a fallback (rfc/039).
- **Raising HISTORY_BUDGET_CHARS**: prefill on every turn for all text, moves the problem.
- **More verbs in the regex**: the ambiguity is in the conversation, not the verb.

## Decision
2026-11-15: **rfc/045 not released.** C meets carry and shifts but not implicit (26/30 < 28) nor edit (15/18 < 17/18).

**D released** 2026-11-15 23:49 UTC (fixes-d cfddc5b, source 0bc1a60dace1, rollback /opt/paperagent/api-backups/paperagent_server.20261115T234956Z): equal or better than 080cddf on every suite but edit, where the gap is E_3 alone and 080cddf fails it the same way in the same hour (16/18 each); the deadline fix is verified on the installed package.

Next attempt at this RFC: on a bare "procedi" whose referent is a question, ask or act by a rule in code rather than by a boundary token; more than 3 reps, since single cases swing 0–3/3 between runs of the same code.

## Consequences
- A filter that fails or is off leaves today's behaviour (regex, no directives quoted).
- A wrong `chat` withholds the write tools; hence "nel dubbio document" and the mixed case.
- A wrong standing directive is only quoted text; the latest intent wins.
- Out of reach: directives older than ~14 lawyer turns, a directive in the middle of a long turn.
- Open for later RFCs: E_3 (an edit rewrites a paragraph not asked for), editing granularity, a citation index for "elenca gli articoli", a reply that exhausts reply_provenance on a step before any write, "[tool: create_document]" written as text (1 in 609), the security findings that need product decisions (WhatsApp tools via injection, per-holder quotas, case-file erasure on revocation).

## Night 2026-11-16: R (D + go-ahead rule) against D, 5 reps alternated
**Where the rule went.** D's `workflow.read_only` already treats "ok procedi con quello che ti ho detto" as work, so a rule there changes nothing. In D's failing run the model asked back ("dimmi quale atto vuoi e per quale fase") and `_in_writing` stayed silent, because the reply was no memo.

The rule is `intents.proceeds(request, history)`, beside `asks_in_writing`. It fires when all of these hold:
- the request is a short order to go ahead, with no "?";
- it has no words that keep the work in the chat;
- the last 3 lawyer turns hold a line, or the last reply offered a draft.

It is computed once in `RunManager.prepare` and logged as `proceedRule` 0/1. The plan carries it. When it holds and nothing was written, `_in_writing` sends the reply back once (GO_AHEAD_NOTE).
- Branch fixes-r d8c5270, source 668610297d48.
- tests/test_proceed_rule.py: 3 tests, failing without the rule. 852 pass, 7 environmental.

**Where it fires.** Checked deterministically on the 43 cases of both suites with their real histories: A_i2 only. On every answer, edit, mixed, control and shift case R runs D's code. In the chain it fired 10/10 on A_i2 and 0 elsewhere.

**Design of the night**
- 00:44–05:46 UTC, eval 8797.
- Each rep in order: D then R implicit at PARALLEL 3, then D then R A_i2 at PARALLEL 1.
- Guards: maintenance, lawyer runs, LLM health, 06:30. A pair guard was ready to drop an unpaired rep 5; it was not needed.

| | D 0bc1a60dace1 | R 668610297d48 |
|---|---|---|
| implicit, 50 | 44 (9, 8, 9, 9, 9) | 46 (9, 9, 9, 9, 10) |
| A_i2 at PARALLEL 3 | 3/5 | 5/5 |
| A_i2 at PARALLEL 1 | 4/5 | 4/5 |
| failures | A_i2 2, A_i1 2, A_i3 1, A_i4 1 | A_i1 2, A_i4 1, B_i4 1 |
| intentMs p50 | 7.1 s | 5.9 s |
| stuck / partial / step_limit | 1 / 2 / 2 | 4 / 2 / 3 |

**Reading the outcomes**
- All of R's stuck runs and implicit failures fall on cases where the rule did not fire, so they are D's code and noise.
- R's A_i2 failure at PARALLEL 1 is reply_provenance exhausted after the rule fired. That is the same mode as 080cddf's A_i2 failure, not a chat/document choice.
- One traceback ("norms explanation failed") came at 05:42:00, during the package switch's shutdown: 4 earlier on eval, pipeline.py identical in D and R. Not new.
- E_3, carry, answer, edit and mixed were not run. SR was not built: implicit D against R alone filled the window.

**Decision 2026-11-16: R not released.** Implicit 46/50 is below the 47/50 bar, although R is above D (44/50).

The bar cannot be met by this rule alone. On 9 of the 10 implicit cases R is D's code, and D itself scores 44/50. Its misses are "mi scrivi il pdf" (A_i1, step_limit or export), "fammi l'atto" (A_i4) and reply_provenance exhaustion. Whether to release R against a bar measured on the cases it touches is the user's call.
