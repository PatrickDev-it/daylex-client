# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (170 lines, ~4272 tokens) to archive/session-0018.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0018.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-12T16:53 -->
## 2026-11-12T16:53 — Diagnosed the preview participant's lost thread (directives in another chat, 10k-char history trim, actions dying at step_limit) and proposed rfc/042 working memory

Goal: explain why the agent "lost lucidity" with the preview participant on 2026-11-12. Three symptoms: a reversed table in the PDF, indirect requests not understood, and actions that were asked for but never carried out. The user also asked for a harness/second brain.
Evidence, read-only (operations.sqlite requests + prompts, runs.jsonl, journal of paperagent-api):
- The PDF style/template directives were given in chat …9a0adb4c (14:46-15:49). "mi scrivi il pdf / ti ho dato prima le direttive" came at 16:06-16:08 in chat …80c3fbad (a separate project). Chats are isolated and there is no per-user memory, so the directives were unreachable.
- Same chat: the defence line from 10:10-10:20 was trimmed. trim_history works newest-first with a 10,000-char budget (last reply 5,000, others 2,000); the morning replies were 827-3,992 completion tokens.
- 3b609cb841b9: create_document, 8 replace_text, grammar refused 4, step_limit 12.
- 514cf67c3352 and 2fbc59a249ef: the same rewrite prompt twice, 1 step, no tools. The gate admitted both (purpose=legal, available/partial).
- 4860ec8d6a1d: 7 update_page calls, step_limit.
- Reversed table: not verifiable on the server, since documents stay on the client. Candidate: checks._fixed_table sorts the rows of any table whose first column contains "data" and moves undated rows to the end. Needs a screenshot.
Wrote rfc/042, PROPOSED:
- A: chat ledger;
- B: user style profile (preferences only, never case facts);
- C: BM25 retrieval over the full conversation;
- D: coreference field in the intent preflight;
- E: action harness (rewrite plan, step budget sized to the pages);
- F: table fix after confirmation;
- a continuity eval suite.
No code or production changes. The reply texts are not logged, so why 16:13 answered without tools is unknown.

<!-- sinapsi:entry 2026-11-12T21:41 -->
## 2026-11-12T21:41 — Same-chat anaphora eval: implicit work requests acted on 5/9, export blocked by grammar false positives, no fixes applied

Goal: user corrected the framing. The problem is in-chat implicit references (anaphora/ellipsis), not cross-chat or user memory; re-check whether today's agent has that skill. Read-only plus one evaluation run.
Data: operations.sqlite requests.prompt (30-day capture) shows the validation chat 64e09f92. "Le direttive" at 16:08 UTC was the defence line the user gave in the same chat at 10:15 and 10:20, not the style directives of chat 0cd9446b. rfc/042's premise 1 is wrong for this case.
Case file: 37-page PDF, 122,554 chars, added 10:06:27, 134 chunks. It was indexed before "cosa dice la documentazione" at 10:07:02, which got a one-step answer with no tools.
Code: admission._case_file -> store.context(session, prompt) ranks attachment passages by the CURRENT prompt only. select_playbooks(prompt, title) and read_only(prompt) also use only the current prompt; only sources and precedents use the conversation. user_message puts "Nessun documento aperto." before the FASCICOLO. Nothing resolves references.
Eval /tmp/anafora_eval.py (local copy in my scratchpad): synthetic judgment, 7-turn replica of the chat, 3 reps in parallel on prod 8787 at about 21:45-22:25 CET, sessions anafora-eval-*, attachments deleted after.
- T1: 3/3 answered from the attachment. Not reproduced, likely because the synthetic file is small enough to be inlined whole.
- Implicit work requests (T5 "mi scrivi il pdf", T6 "le direttive", T7 "riscrivila"): acted on 5/9. Every document created carried the earlier defence line.
- Failures: "quale documento?" with 5 options plus "non c'è un documento aperto"; answering a previous question again; advocacy refusals ("non posso scrivere un atto che sostenga...").
- T7 with the gender clause acted 3/3, so that clause does not explain the 16:13 inaction.
- T4: one source-verification error replaced a whole answer.
- Grammar gate: blocked export on legal abbreviations (artt., dott., doc., medico-legale) in every rep, and one reply leaked confused reasoning. This confirms the 16:08 refused grammar:4 reading. The gate has no budget.
- Page-by-page writing hit step_limit twice.
Open: reproduce T1 with a 120k-char PDF-sized case file. Nothing was fixed or deployed.

<!-- sinapsi:entry 2026-11-12T22:03 -->
## 2026-11-12T22:03 — Deep research on in-chat anaphora and implicit work orders: rfc/042 withdrawn and neutralised, rfc/043 "richiesta risolta" in the intent gate proposed

Goal: the user asked for a deep, "Google-level, less is more" research on established and innovative solutions for anaphora, ellipsis and implicit work orders inside one chat. It follows the same-chat eval (implicit requests acted on 5/9).

Research: 3 parallel web agents on primary sources.
- Contextual query rewriting (CQR):
  - LLM4CS beats trained rewriters; on iKAT 2023 the best automatic run 0.438 beat manual 0.412.
  - Production systems (Azure demo, LangChain, LlamaIndex, Alexa) use the rewrite for retrieval/routing and keep the original plus history for the answer.
  - Adobe: gated rewriting beat always/never, and replacing the message caused errors.
  - ReALM: candidate selection reaches 97-98%.
- Multi-turn: Laban 2025 — sharded ~90→65, concat keeps 95%, recap recovers about half; a generic summary gives no gain while a reconstructed instruction gives +20.
- Clarify vs act: over- and under-asking are both real; ask only if the context cannot answer.
- Over-refusal: role framing belongs in the system prompt.
- Memory/context: full context beats Mem0 on LOCOMO (72.9 vs 66.9); masking ≈ summarisation; skip retrieval over turns and a larger history budget.

Code check:
- admission._draft keys _case_file, select_playbooks and read_only on the literal prompt. `conversation` (all user turns) feeds only precedents and sources.
- scope.IntentGate sees the last 6 messages bounded to 500 chars and returns only purpose/capability (max 100 tokens).

Docs:
- rfc/042 rewritten as WITHDRAWN: wrong premise, out of scope, client case data removed.
- rfc/043 PROPOSED: the gate emits self_contained, task and turns; `topic = task or prompt` feeds the three layers; the model message keeps the original text plus a labelled interpretation line and re-injects the referenced user turns; "Nessun documento aperto" reworded; prompt rule and role sentence only if the suite needs them; a continuity suite (10 implicit, 10 controls, 5 topic shifts, ×3).

Nothing was built or deployed. The memory file was corrected.

<!-- sinapsi:entry 2026-11-13T07:46 -->
## 2026-11-13T07:46 — rfc/043 measured overnight under maintenance: quoted turns raise implicit requests from 50% to 75% but miss the 9/10 bar, not released

Goal: put production in maintenance until 08:45, take a baseline on the continuity suite, then implement and measure rfc/043 steps 1-3 (the request resolved in the intent gate).
Maintenance: deploy/maintenance.sh installed as /usr/local/sbin/daylex-maintenance on|off|status, with a transient timer to switch it off at 07:45 UTC. At 07:46 /v1/client/status returned maintenance=false.
Eval: a transient unit paperagent-eval on 127.0.0.1:8797 ran on the same GPU, 3 runs in parallel, with frozen histories (benchmarks/continuity: replica, histories v2, baseline, candidate and lean json files).
Variant fc7a98c (the gate writes a `task` of up to 300 chars): implicit 20/30, but gate p50 9.6 s with 5 timeouts. Rejected.
Variant f8e9303 (the gate names up to 3 of the user's turns, quoted verbatim after the request under RECALLED_MARKER; topic = prompt + turns for case-file passages and playbooks; read_only stays on the literal prompt; "Nessun atto aperto nell'editor." wording): implicit 15/20 (penal A 8/10), 0 clarifications, controls 20/20, shifts 10/10, gate p50 5.6 s against 4.0 s.
Baseline 064a9c87a693: implicit 15/30 (A 2/15), clarification loops ("quale atto?", "non c'è un documento aperto").
Criterion was ≥9/10 implicit with gate +≤1.5 s: not met. No deploy. Production stayed on 064a9c87a693 with no restart all night.
Remaining failures: 3/5 are stuck or step-limit drafting runs (about 25% of all runs, independent of rfc/043); 2/5 wrote the thesis in chat instead of a document (the step 4 default-to-action rule, not approved).
Tests: tests/test_resolved_request.py (5) plus the updated bound in test_intent_web.py; the 7 pre-existing failures are unchanged with and without the change.
Commits on the local branch rfc043-resolved-request (Daylex root repo): fc7a98c, f8e9303, debaca3 (maintenance.sh). Not pushed.
rfc/043 status: MEASURED, NOT RELEASED, with the results table.
Open: the user decides the next step (drafting-loop stability, step 4, a 3-rep repeat). Point 4 A/B of the night plan was not run because the user never chose.

<!-- sinapsi:entry 2026-11-14T05:36 -->
## 2026-11-14T05:36 — rfc/043 + rfc/044 released (080cddf, source 5218a0408e21): implicit work 15/30 -> 29/30, completed drafts 14/28 -> 29/35, no same-night regression

Goal: during maintenance (until 08:30 UTC 14-11), stabilise the drafting loop (rfc/044), measure at 3 reps, add step 4 only if still needed, and release only net measured improvements.

Changes, on branch rfc044-drafts-through in the Daylex root repo, scratchpad worktree:
- 631c126 rfc/044: provenance.CaseFile (the whole case file, lazy, precedents excluded); is_given as one rule for checks.invented and _values_missing; `[doc. N, p. M]` resolved by production number; checks.resent_unfounded (a value refused and sent again becomes [importo]/[data] at the server); Plan.case_facts.
- 080cddf step 4: intents.asks_in_writing plus hooks._in_writing. An atto argued in chat with nothing written goes into the document once; it fires only on "act" requests.

Verified on the continuity suite (eval 127.0.0.1:8797, 3 runs in parallel):
- 631c126: implicit 26/30, controls 26/30, shifts 15/15.
- 080cddf: implicit 29/30, controls 26/30, shifts 15/15.
- Baseline 064a: implicit 15/30, controls 29/30, shifts 15/15.
- Run log, drafts completed: 14/28 -> 29/35; stuck or step_limit 14 -> 6; refusals provenance 44 -> 35 and facts 29 -> 2; draft p50 727 -> 498 s.
- The lost controls are all explicit drafting requests where the model asks or argues instead. A same-night A/B, 4 reps of A_c3/B_c3/F_c2: 064a 10/12, debaca3 10/12, 080cddf 11/12. That is model variance.
- Single-user A/B, 12 answer cases (single_user.py): 064a 573 s total, first text p50 16.8 s; 080cddf 599 s, 12.7 s. Filter p50 about 2.4 -> 2.9 s. Under load the filter goes 4.0 -> 5.6 s with 2 timeouts out of 75.
- pytest: 842 passed. The 7 failures are pre-existing and identical on old code.

Release:
- rollout-api.sh, activeRuns 0, at 05:33 UTC. /health shows source 5218a0408e21; maintenance is still on; LLM untouched.
- Public /v1 still answers 401 without a key.
- Tag server-deployed-5218a0408e21 on 080cddf. Rollback dir /opt/paperagent/api-backups/paperagent_server.20261114T053259Z.
- rfc/043 and rfc/044 were written with results; paperagent-eval was stopped.

Open:
- The anchors check loops on penal atti, up to 48 min under load.
- Root master lacks 080cddf (subtree merge plus bc234f9).
- About 1 in 6 explicit drafting requests answered with questions, on 064a too.
- Nothing pushed.

<!-- sinapsi:entry 2026-11-14T10:43 -->
## 2026-11-14T10:43 — admin.daylex.it 500 since the 05:33 rollout fixed: admin_dist link restored (6fd1fd7), rollout-api.sh now carries it and checks /admin

Goal: the user reported admin.daylex.it not answering; check everything.
Cause (journal): FileNotFoundError .../paperagent_server/admin_dist/login.html. The 05:33 rollout of
080cddf (rollout-api.sh) moved the whole package to api-backups; admin_dist is a symlink owned by the
admin receiver, absent from the bundle, so it was dropped. Same trap as 2026-11-12, then a manual
lesson line. 5 failed admin requests (05:55, 10:36-10:37); 0 preview runs since 13-11 13:33.
Fix on the host: verified the 12 manifest hashes of /opt/paperagent/admin-assets/6fd1fd7681bd-b2hmpc_4
(the release live before, commit 6fd1fd7), recreated the link atomically under admin-assets/.lock
(admin_dist.next + os.replace), no restart. Receiver checks: anonymous /admin = login.html, bearer
/admin = index.html, both 200 + noindex. Public: admin.daylex.it / and /admin 200, /v1/admin/overview
401 anon; with token overview 200, session 204, 13/13 assets 200 and hash-identical.
Fix in the repo (uncommitted): deploy/rollout-api.sh copies the live admin_dist link into the stage
(replacing any bundled dir) and its health loop also requires /admin (Host admin.daylex.it) = 200 when
the link exists, else rollback. Verified: bash -n, LF only, carry-over on a dummy dir on the host,
new health snippet exit 0 against live 5218a0408e21.
Also found: unattended-upgrades at 06:16 (glibc 2.43-2ubuntu2.7) made needrestart restart
paperagent-api, -llm, -retrieval, -voice, -ocr, -grammar, -priority. All active; LLM /health ok,
4 slots idle, test completion 'ok' at 31 tok/s; API source still 5218a0408e21.
Rest checked: maintenance off at 08:30 by the timer; daylex.it 200, release.json 200; no failed units;
disk 56%. Open: whether to exclude paperagent-* from needrestart (user's call); commit of rollout-api.sh.

<!-- sinapsi:entry 2026-11-14T13:05 -->
## 2026-11-14T13:05 — rollout-api.sh admin-link fix committed (425f3b3); needrestart auto-restarts of paperagent-* kept by user decision

Goal: act on the user's two answers to the 10:43 report.
1. needrestart: the user keeps unattended-upgrades + needrestart restarting paperagent-* automatically,
   no exclusion. Nothing changed on the host. Recorded as a decision in lessons and in the
   edge-security memory, so the exclusion is not proposed again unless a restart breaks a real run.
2. Commit: deploy/rollout-api.sh committed on root master as 425f3b3 (only that file, 16+/3-).
   It carries the receiver's admin_dist symlink into the stage and its health loop rolls back unless
   /admin (Host admin.daylex.it) answers 200 when the link exists. Verified before commit (10:43
   patch): bash -n, LF only, carry-over on a dummy dir on the host, health snippet exit 0 on live.
   Not yet exercised by a real rollout.
Not committed: the Sinapsi files under .sinapsi/ and the untracked paper_agent_server/deploy/maintenance.sh
(same purpose as debaca3's on the rfc044 branch); they wait for the subtree merge decision.
Nothing pushed (no remote). Production unchanged: API 5218a0408e21, admin release 6fd1fd7.
