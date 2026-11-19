# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (154 lines, ~4225 tokens) to archive/session-0019.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0019.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-14T22:03 -->
## 2026-11-14T22:03 — Read-only review at 22:00 UTC 14-11: production healthy, still no preview run on 080cddf; this PC's app stuck on build 1301 (self-update to 1801 failed 10:37 UTC); next steps listed

Goal: the user asked for the suggested next steps across every open problem, including the other recent chats.
Read-only checks:
- Production at 22:01 UTC: /health ok, source 5218a0408e21, activeRuns 0.
  - api, llm, retrieval, voice, ocr, grammar, priority and caddy all active; no failed units.
  - Maintenance off; disk 56%; uptime 30 d.
- runs.jsonl: last run still 2026-11-13 13:33 UTC, so 080cddf has had no real run yet.
  - operations.sqlite: 18 requests since then, all POST /v1/documents/review 200, 16 of them at 10:37 UTC today from one device.
- Devices (users table): key#1 Windows 0.1.0+1301 (last seen 10:37 UTC); key#2 Windows 1801 (13-11 13:34); key#3 macOS 1801 (13-11 01:43).
- This PC's %APPDATA%/PaperAgent/logs/update.log: at 11:37 local it downloaded and verified b1801, then "the app did not quit: the installer gives up".
  - This is the pre-1601 Windows updater defect (fixed in 1601 on 12-11), so key#1 is this PC.
  - It needs one manual install from daylex.it. Auto-update plus relaunch from >=1601 has still never been observed.
- Other Daylex Claude chats (3fc8fcb1, 129cd36b, bae63684, a4ef91bd) all end 11-12 Nov; their outcomes are already in the archives.
  - Still open from them: the Mac install path (terminal script vs paid notarization; user never chose); the Mac update.log never sent; the preview participant's reversed PDF table (needs a screenshot); rfc/041 proposed; the flaky test_language_bias run.
- The grammar-gate false positives on legal abbreviations (12-11 eval) have no recorded fix. query_graph was weak; not verified in code.
Nothing changed: no code, no host, no commit.

<!-- sinapsi:entry 2026-11-15T23:51 -->
## 2026-11-15T23:51 — Maintenance window 14-16 Nov: rfc/045 measured (A/B/C) and not released; D (080cddf + 9 independent fixes, incl. a year-early notification deadline) released 23:49 UTC as 0bc1a60dace1

Goal: during the maintenance window (until Mon 16-11 07:45 UTC), improve chat-vs-work transitions, implicit requests, and directive carry-over (rfc/045). Release only if measured positive.
Built on branch rfc045-conversation (scratchpad worktree rfc043).
- 21e2b1c: filter `deliver`/`standing`, workflow.reading, STANDING_MARKER.
- Nine independent fixes, each with a test that fails without it: fac656f, 44c7993, 7de917b, 550315a, 301483b, 6e4ed31, f7b5854, 39ec7d3 (terms: a sentence-closing date taken as the notification date, deadline off by a year, live in production), c689032 (OGGI is not an invented date).
- c2631d9: standing never fired, because the turns also sat in `turns`.
- 723b941: deliver sentence for "procedi".
Eval on 8797, PARALLEL 3, 3 reps; baseline is 080cddf. Table in rfc/045.
- A: edit 18/18; implicit fell to 24/30 (A_i2 deliver=chat 3/3).
- B (+2de1bc5, one-message batching): edit 14/18 → reverted (18dbad6).
- C: carry 6/9, shift 15/15, standingTurns>0 in 21 runs, but implicit 26/30 (<28) and edit 15/18 → rfc/045 NOT released.
- A_i2: the 43-case probe omitted the catalogue and page samples, so it lied. The exact message, dumped on the eval instance (eval-only diag) and replayed, gives chat when idle and document 8/8 under load → boundary case; a prompt sentence cannot fix it.
- D = 080cddf + the 9 fixes (branch fixes-d, cfddc5b; cherry-picks are clean). Local suite 849 pass, 7 environmental failures as before.
  - Eval: answer 23/24, carry 5/9, mixed 3/3, implicit 27/30, control 29/30, shift 15/15; edit 14/18.
  - Same-hour rerun of edit only: baseline 16/18, D 16/18. E_3 fails the same way on 080cddf: clarifying question, unasked rewrite of the intro paragraph.
Release:
- Production was verified identical to 080cddf (diff -r, rc 0).
- Bundle SOURCE_SHA = 0bc1a60dace1, equal to the measured eval package.
- Master's rollout-api.sh at activeRuns 0 → installed. Rollback dir is /opt/paperagent/api-backups/paperagent_server.20261115T234956Z.
- Health ok, admin 200, maintenance still on (it lives in SQLite).
- Deadline fix verified on the installed package (smoke_terms.py → 14/12/2026).
- paperagent-eval stopped. No push, no LLM change.
Lost time: a pgrep self-match waiter stalled the chain for about 11.5 h. Lessons: eval-waiter-pgrep, eval-probe-fidelity.

<!-- sinapsi:entry 2026-11-16T00:28 -->
## 2026-11-16T00:28 — Read-only review 16-11 00:27 UTC: production D idle under maintenance, nothing running overnight, no real preview run since 13-11; external rfc/045/E_3/monitoring message assessed

Goal: the user asked for a deep analysis of the project's current state, an explanation of the external session's three-point message (rfc/045 continue/close, E_3 unasked paragraph rewrite, first real runs check), and what is running on the server tonight.
Read-only checks at 00:27 UTC 16-11:
- /health: source 0bc1a60dace1, activeRuns 0, slots 4, intentGate enforce. /v1/client/status maintenance true.
- Units: api, llm, ocr, grammar, retrieval, voice, priority active; paperagent-eval absent (stopped); no transient eval unit.
  daylex-maintenance-off.timer next 07:45 UTC.
- llama-server metrics: requests_processing 0, deferred 0. GPU idle.
- chain.log: last chainE ended 23:47:53 UTC (edit same-hour rerun: 080cddf 16/18, D 16/18).
- runs.jsonl: 5,641 rows; last real preview run 2026-11-13 13:33 UTC. Neither 080cddf (14-11) nor D (15-11) has served a real run yet.
- Rollback dir /opt/paperagent/api-backups/paperagent_server.20261115T234956Z exists.
- Root repo: master 425f3b3; fixes-d cfddc5b and rfc045-conversation 18dbad6 are worktrees in session 02b48f4b's scratchpad; nothing pushed.
Assessment given to the user:
- "Standing directives work, 5/9 -> 6/9": the mechanism fires (standingTurns>0 in 21 runs) but +1/9 is within the 0-3/3 noise; D without standing is also 5/9. Standing alone was never measured.
- The "27/30" is the eval figure for D, not production; the rfc/045 bar was 28.
- A_i2 flips with load (chat when idle, document under 3 runs): with production at peak 2 concurrent it tends to fail.
- E_3 is live in production and is a trust issue; a deterministic post-edit diff check is the cheapest first step.
- About 7 h of the maintenance window are unused tonight; options: 5-rep rfc/045 targeted run, or the capacity load test. Both need the user's OK.
Nothing changed: no code, no host, no commit.

<!-- sinapsi:entry 2026-11-16T01:50 -->
## 2026-11-16T01:50 — rfc/046: perf-20261116 (12 commits, 7 switches off) and merge-fixes-d for master, written without the GPU; nothing released

Goal: the user's brief to a second session on the night of 2026-11-16. Cut the measured bottlenecks in software while the other session measured rfc/045 on the GPU: writing is 81 % of a run (p50 103 s), re-reading 16.5 %, and 10 of 40 runs did not end done. Rules: zero model requests, no service or production change, nothing released, separate branches, every new behaviour behind a switch that is off.

What changed (root repo branch perf-20261116 from fixes-d cfddc5b, not pushed; one commit per point, each with a test that fails without it):
- d37dceb A: every call names its phase; the log gains calls and phaseTotals.
- 02dcedd B1 STABLE_HISTORY: a follow-up re-reads 22.7k → 5.5k chars.
- 32a4009 D1: tests for the 10 unfinished runs.
- e05f78c C4: a create_document cut at 4096 keeps its closed pages.
- c774d86 C3 TARGETED_REPAIR: only the contested sentences are repaired.
- 1448874 D2 EDIT_SCOPE: an edit of blocks the request does not name is refused once (the E_3 gap).
- d9aee0a E3: daily backup with restore check.
- 1d445d4 E2: 60 s watchdog, channel "nessuno".
- ff1aecb E1: GET /v1/admin/goals.
- 6966b95 C1 NORMS_CARD_LINES: card 583 → 236 tokens.
- 97097b6 C2 SHORT_ANALYSIS: −26 to −42 % tokens.
- 0eba9b5 B2 INTAKE_SLOT / INTAKE_PREFIX: the filter in its own slot, or starting as the run in the run's slot.

F: branch merge-fixes-d has 943bf56 (subtree merge, paper_agent_server = fixes-d byte for byte) and 0b709fa (master's rollout-api.sh). master is not moved.

How it was verified:
- `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider --continue-on-collection-errors` on 0eba9b5: 7 failed (known, environmental), 973 passed, 20 skipped, 1 error (fcntl), as on fixes-d plus the new tests.
- On the host, only read-only scripts at nice 19 / ionice idle:
  - D1 causes from runs.jsonl, the journal and operations.sqlite (mode=ro), counts only;
  - B2 baseline: intentMs p50 3.07 s, intentPromptTokens p50 2,981;
  - E3 restore test into a copy: 6/6 tables, 38/38 sha256, disk 42.22 % free before and after.
- llama.cpp 7fe450e read in source: id_slot, the defer on a busy slot, checkpoints.

Open:
- Measure each switch alone, on vs off, in a GPU window.
- B2 needs llama-server to have a single API client.
- Schema enforcement with tools present is unverified.
- The user decides the alert channel, the master fast-forward (it drops bc234f9's retrieval keys) and the window.
- cards-20261116 and ops-20261116 are source branches with committed __pycache__: never merge them.

<!-- sinapsi:entry 2026-11-16T05:47 -->
## 2026-11-16T05:47 — rfc/045 R (code rule for a bare "procedi" on a discussed line) measured 5 reps alternated against D: implicit 46/50 vs 44/50, A_i2 5/5 vs 3/5 under load and 4/5 each when idle; below the 47/50 bar, not released

Goal: the user's night plan. Measure rfc/045 candidates against production D (0bc1a60dace1) with 5 reps alternated on the cases that matter, and release only on their criteria.
Step 0 (00:31 UTC): D live, activeRuns 0, maintenance true, eval stopped. Last real run 13-11 13:33, in /var/log/paperagent/runs.jsonl, not /var/lib.
Finding before coding: D's workflow.read_only already treats A_i2 as work, so a rule at the three read-only points the plan named would change nothing.
- D's failing run asked back "dimmi quale atto vuoi e per quale fase" and wrote nothing.
- _in_writing fires only on a memo in chat, so it stayed silent.
R = fixes-r d8c5270 (source 668610297d48), built on fixes-d:
- intents.proceeds(request, history): a short order, no "?", no words that keep it in chat, a line in the last 3 user turns or a draft offered.
- Computed once in RunManager.prepare, logged as proceedRule 0/1, carried as Plan.proceeds.
- _in_writing elif sends GO_AHEAD_NOTE once.
Tests:
- tests/test_proceed_rule.py: 3 tests; D's hook gives [] on the asked-back reply.
- Full suite: 852 passed, the known 7 failures.
Deterministic check over the 43 cases of both suites with real histories: the rule fires on A_i2 only. On answer, edit, mixed, control and shift cases R is D's code.
SR was not built: implicit D vs R at PARALLEL 3 plus A_i2 at PARALLEL 1 filled about 300 of the 330 minutes.
Dry runs: R A_i2 at PARALLEL 1 → proceedRule 1, document created. D B_i2 ok.
Chain eval-chainR, 00:44–05:46. Per rep: D then R implicit at PARALLEL 3, then D then R A_i2 at PARALLEL 1. Guards: maintenance, u_ runs, activeRuns, LLM health, 06:30. A pair guard was ready to drop an unpaired rep 5; it was not needed.
Results:
- D: implicit 44/50 (9,8,9,9,9), A_i2 3/5 at PARALLEL 3 and 4/5 at PARALLEL 1, intentMs p50 7.1 s.
- R: implicit 46/50 (9,9,9,9,10), A_i2 5/5 and 4/5, intentMs p50 5.9 s. proceedRule fired 10/10 on A_i2 and 0 elsewhere.
- R's stuck runs and other failures are all on non-firing cases, i.e. D's code.
- R's A_i2 miss at PARALLEL 1 was reply_provenance exhaustion.
- The one traceback (norms explanation) fell inside the 05:42 package switch shutdown. It is not new.
Decision: R not released. Implicit 46/50 is below the user's 47/50 bar.
The bar is out of reach for a rule touching one case, since D's own code scores 44/50 on the other 9 cases. The user decides.
paperagent-eval stopped at 05:46. Production untouched: D, maintenance on until the 07:45 timer.

<!-- sinapsi:entry 2026-11-16T06:09 -->
## 2026-11-16T06:09 — rfc/046 safe package LIVE 05:59 UTC: ab4adf63d1ce (perf f3c38e7, switches off, retrieval keys required), all checks passed; E3 backup installed by hand, E2 not

Goal (second brief of the night): release the SAFE rfc/046 package to the preview participants before 07:45 UTC. Retrieval keys first, an offline proof, wait for the night chain, rollout with checks, then E3 by hand.
Retrieval keys: perf f3c38e7 and merge-fixes-d 098e7d3.
- deploy/api.env: URL, dense, rrf; common.env: RETRIEVAL_PORT and RETRIEVAL_INDEX; the retrieval unit reads them.
- config.py requires them, so the API refuses to start without them; /health shows both modes; 4 tests fail without the change.
Offline proof:
- The 19-scenario replay kit was gone from the host's /tmp, with no local copy. A pytest request recorder replaced it (scratchpad recplug/reqrec.py + reqdiff.py).
- 72 tests, 498 requests (554 with production's switches forced), two runs each: byte-identical to fixes-d.
- Only a test-order documentId counter (identical run alone) and perf-only tests differ. perf-r (rebased on fixes-r, 9b86aaa) against fixes-r: same result.
Wait:
- chain.log `chainR done` 05:46:09. The night session closed at 05:50 and kept D (R 46/50 against the 47/50 bar), so the base is D.
- paperagent-eval is itself a transient unit; the precondition allowed it only if idle. It was stopped.
Install, scratchpad srv046/r046s_install.sh (copied to the host's /tmp):
- Preconditions passed; the staged config was checked against the running API's /proc environ; then master's rollout-api.sh.
- 0bc1a60dace1 → ab4adf63d1ce at 05:59:09; rollback in api-backups/paperagent_server.20261116T055909Z.
- Checks: /health ok, dense, rrf; /admin 200; smoke_terms ok; /v1/admin/goals 200; 0 journal warnings.
Test run:
- Maintenance makes POST /v1/agent/runs refuse every token, the host's included, so it ran in-process (r046s_testrun.py): done 65.4 s, 4 calls, phaseTotals intake/law_query/reply/norms, 13,881 tokens read and 1,526 written, 0 degraded retrieval branches.
- Validated locally with a scripted model: it passes on perf and perf-r and fails on D (0 calls).
E3:
- Installed /opt/paperagent/bin/backup, the unit and the timer (next 17-11 03:34 UTC); BACKUP_* appended to /etc/paperagent/common.env (copy .pre-e3-20261116T060054Z).
- The first create/verify failed: outside /opt/paperagent/api the venv imports install.sh's stale pip copy, which has no backup module.
- Fix: perf 6c2bdab, perf-r c1b5e2b, python -m from the API unit's WorkingDirectory; its test fails without it.
- Then create: 39 files, 6 tables. verify: 39/39, integrity ok, rows 6/6. E2 not installed.
Verified: full perf suite on 6c2bdab: 977 passed, the 7 known failures, 20 skipped, 1 fcntl error; systemd-analyze verify 0; the maintenance-off timer is still at 07:45.
rfc/046 gained a Release section (compressed back to 3,997 tokens); memory paperagent-rfc046-perf updated.
Open: E2 (alert channel); master fast-forward; api.env lacks CASE_PREWARM, LEGAL_QUERY_PLANNING and SEMANTIC_AUDIT_MODE (not read on the host).
