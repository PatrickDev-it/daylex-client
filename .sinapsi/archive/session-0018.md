# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (94 lines, ~4376 tokens) to archive/session-0017.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0017.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-12T14:18 -->
## 2026-11-12T14:18 — rfc/040 live: chat reply streamed a verified sentence at a time (first text 9-25 s → 3.6-10.9 s), six adversarial review rounds, STREAM_REPLY=on

Goal: the user said "procedi" on showing the reply as the model writes it, with the checks running alongside. That is rfc/040, deployed API-only under the autonomous-deploy rule for measured gains.
What changed (work tree scratchpad/work/paper_agent_server, 75f8c14..065b660, 8 commits):
- progressive.py (Draft, settled/reader_spans, gap, dedup of repeats) and hooks.probe judge before + prefix on every settled sentence; the final follow_up decides and counts.
- hooks.unread is the one definition of the text the user has not read. The relanguage and memo_in_chat rules judge only that part.
- language.unquoted keeps quoted English clauses out of the language ratio. checks.edits is one predicate for both "streams" and the memo rule.
- held is now a list of check names. shown_note and the repair wording tell the model to continue without repeating or apologising.
Reviews: six rounds (21+12+6+2+1 confirmed, last round dry).
Notable finding found on staging, not by review: the round-3 pessimistic memo hold stopped 4/4 ordinary answers (held=1 everywhere, verified with memo_in_chat on the real texts). It was replaced by unread.
Verification:
- pytest 815 passed, the 7 dart/admin failures pre-exist; ruff clean. Each new rule was mutation-checked to fail without the change.
- Staging 8795: 5 questions from the validation scenario plus intent canary 7/7 on every version.
- Production after rollout (source cb511c7211ae): first text 3.6/10.7/10.9/4.2 s vs off 9.2/25.4/20.3/15.3 s, 4-16 pieces per reply, no held, canary 7/7.
- Public 401 without a key; admin workflow 200; 0 tracebacks; staging unit stopped.
Deploy:
- Pre-diff live vs bundle: only rfc/040 files differ.
- admin_dist link carried (9f8b58540cac-4gjlfy5f); STREAM_REPLY=on appended to /etc/paperagent/api.env (backup $o/api.env.before-040).
- Rollback dir /opt/paperagent/api-backups/paperagent_server.20261112T141134Z.
Open:
- The local Downloads/Daylex/paper_agent_server is NOT git and diverges from the base, so it was not updated. Patches are in scratchpad/rfc040-patches.
- The norms card still blocks the composer until done (needs an app signal); legal planning takes 7-9 s before the first token; the intent gate is slow under load; the consult-refusal loop is open.

<!-- sinapsi:entry 2026-11-12T15:01 -->
## 2026-11-12T15:01 — Admin experience refoundation on branch admin-experience (8547c4e, 6fd1fd7): attention list, instant filters, undo, guarded key; NOT published

Goal: the user asked for a UX refoundation of admin.daylex.it (UX DNA, cognitive audit, IA, flows, feedback, error prevention, trust), changing behaviour rather than the look, and with no backend change.
What changed (scratchpad repo paper_agent_server, branch admin-experience from main 9f8b585):
- admin-tools/EXPERIENCE.md is the interaction contract: 9 principles, before/after audit, URL params t/h/vista/stato/esito, feedback vocabulary.
  - PRODUCT.md pointed at a missing docs/admin-experience.md and now points to EXPERIENCE.md; DESIGN.md names it in its authority chain.
- Overview opens on "Da fare": paused service, unfinished requests, people who never activated their key, each with one next action, and a clear sentence when there is nothing to do.
- Filters apply on change and live in the URL. Applica, Aggiorna, Pausa and the footer were removed.
- New actions.js: changeAccess and setService. Suspend/reactivate and service pause/resume run at once and offer Annulla in a transient toast (store.notify/dismiss). Only rotate and delete are confirmed; delete offers "Sospendi invece".
- The key modal names the person and guards a close without a copy ("Hai copiato la chiave?").
- Users: an access filter (Connessi / Da attivare / Sospesi). Attività: named conversations, a Richieste view, "Solo non completate".
- Person panel: access state and actions first. Service state and its control sit in the sidebar foot.
- CSS: "Experience" section appended to console.css (ASCII-only, classes through c()).
Verified:
- node build.mjs → "Vue admin build verified: 14 files"; deploy/verify-admin-build.py → ADMIN_BUILD_VERIFIED.
- pytest tests/test_operations_api.py → 17 passed.
- Full Playwright: 94 passed. Failures: the known webkit secure-cookie test (also fails on main), and chromium logout 1 in 5 on the branch (10/10 on main).
  - Cause: logout() locks, then location.reload(); the test's goBack raced the reload ("Not attached to an active page").
  - Fix in the test: wait for the load event (6fd1fd7). After it: 45/45 over 3 browsers ×15.
- New tests/experience.spec.js has 7 tests: filters, activity, undo, delete→suspend, pending person and key guard, service pause plus undo, 390px.
- Screenshots checked at 1440, 390 and 2560.
Open: NOT merged, NOT published — the user's explicit OK is needed (this is not the explainer area).

<!-- sinapsi:entry 2026-11-12T15:06 -->
## 2026-11-12T15:06 — Admin experience refoundation LIVE on admin.daylex.it (main 6fd1fd7, user OK), files verified identical

Goal: publish the admin experience refoundation (8547c4e + 6fd1fd7) after the user's explicit OK ("ti do l'ok mettilo online").
Steps:
- git fetch: origin/main was still 9f8b585. ff-merged admin-experience into main and pushed (HEAD 6fd1fd7681bdeb0b0231cb4355bf90798e83f7c5).
- Packed admin_dist (14 files) with `tar --force-local` and sent it to the receiver.
  - Without --force-local, tar on Windows reads "C:" as a remote host. The first attempt failed before the upload and sent nothing.
- Receiver answered ADMIN_RELEASE_OK 6fd1fd7…; release folder /opt/paperagent/admin-assets/6fd1fd7681bd-b2hmpc_4.
Verified:
- 13/13 built files have the same sha256 as live.
- manifest.json differs only by design: the receiver carries the previous release's 3 assets so open tabs survive, and records releaseAssets, which equals the 9 new assets.
- Anonymous GET /admin answers 200 with the login document only; assets give 404 by design.
- An authenticated check run on the server: login 200, the document references b16451d6754f18b6.js and d9610c9893be9e54.css, both 200; logout 200. The credential was read from admin.env and never printed.
Open: nothing for this patch. The branch admin-experience is now equal to main.

<!-- sinapsi:entry 2026-11-12T15:11 -->
## 2026-11-12T15:11 — Validation report triaged and applied: answerNow ends the consult loop, progress lines with word counts, CASE_PREWARM live; sintesi trim refuted; rfc/041 proposed

Goal: apply in depth the corrections in a report written against the old snapshot 20eb89b3564b.
Triage against the live source: CLARIFY_REPLY was already removed by rfc/039 and streaming already exists (rfc/040). The real defect was a STUCK after consult refusals (preview run 9e1168 had 19 search_limit refusals).
Commits in the scratchpad work tree:
- 8b0a81b answerNow: after the consultations close, a refused search leads to one step with tool_choice none plus ANSWER_NOW_NOTE, and a written <tool_call> is never shown.
- f59e410 progress: "Sto scrivendo · circa N parole", and a word count on analysis/checklist/norms (PUBLIC_PROGRESS_DETAILS).
- a45f349 CASE_PREWARM: chunks embedded in batches of 24.
- 38daed5 while a case warms, its searches go straight to bm25.
Exports are in fixes-20261112-patches/.
Measured:
- Retrieval probe at activeRuns=0: a 400-chunk case meant 2 searches of 5 s each falling to bm25. That is the "15 s hole" (5 s quanta).
- Staging: time outside the model 5.3 s → 0.2/1.7/0.2 s, fact found 3/3, decode unchanged.
- Norms card without sintesi: −12 % tokens and one fit verdict flipped. Not applied.
Deploy 15:00 UTC: source 064a9c87a693, backup api-backups/paperagent_server.20261112T150051Z, CASE_PREWARM=on in api.env (backup api.env.before-041).
Production check:
- case bench gap 2.4/0.2 s;
- first text 3.2-10.9 s;
- canary 7/7, public 401, admin 200, 0 tracebacks.
Staging stopped.
rfc/041 (retractable streaming, opt-in via X-Client-Capabilities) is only PROPOSED. Lessons were compressed: Pitfalls split into 5 sections and lines wrapped to ≤ 105 chars.
Open:
- No repro with the preview participant's identical inputs (it needs their private files).
- OCR unchanged.
- Norms card off the critical path needs an app release.
- The retrieval service TTL runs from creation; the service was not changed.

<!-- sinapsi:entry 2026-11-12T15:24 -->
## 2026-11-12T15:24 — App: streamed reply typed in a word at a time and chat column widened 760→up to 1180 px; committed on local branch chat-typed-wide (439eaa6), NOT published

Question: had the app been aligned and released for today's server changes? No: no app release had been made for them. Installed apps already show the progress lines (they render the label and detail of status events), but the reply streamed by rfc/040 landed one sentence at a time, and the chat column was a fixed 760 px.
I cloned daylex-client fresh (main 8a990bc) into scratchpad/client and changed it on branch chat-typed-wide (commit 439eaa6).
- New ui/chat/components/typed_reply.dart (TypedReply, revealCut): what has arrived is revealed a word at a time, at least 90 chars/s and never more than 1.2 s behind. A cut never lands inside a source reference [atto, p. N], a link, bold, code or math. Complete replies and reduced motion show the text whole. A reply that ends mid-reveal finishes revealing.
- chat_view.dart: chatColumnWidth(available) = (available - 64) clamped to 760..1180. Transcript and composer use it through a LayoutBuilder; _AgentMessage renders through TypedReply.
Verified:
- flutter analyze clean;
- test/typed_reply_test.dart 8/8 (2 mutants killed: no reveal, no atomic spans);
- full flutter test: 357 passed, 4 skipped;
- flutter build web --release OK.
NOT pushed: a push to main releases to the preview channel, and it needs the user's explicit OK.
Cards keep their own widths (CardWidth). The local Downloads paper_agent is not touched.

<!-- sinapsi:entry 2026-11-12T15:31 -->
## 2026-11-12T15:31 — External audit of the 12 Nov server fixes: 3 untested claims now have tests (b4cb1dc), warm-up rate corrected, lessons rewrite losses restored, overclaims recorded

Goal: the user pasted an external audit of the 15:11 patch (answerNow, progress lines, CASE_PREWARM). Its findings were checked against the code and the host journal, and the parts that can be fixed were fixed. Production was not touched.
Code, scratchpad work tree paper_agent_server, commit b4cb1dc (patch exported to fixes-20261112-patches/):
- test_progressive: the answer asked for without tools is never streamed. GOOD plus a call written as text; nothing of it is shown.
- test_runs: a run with a case file warms it only with CASE_PREWARM on, parametrized on/off with CaseProvider monkeypatched.
- test_public_progress: ANALYSIS, CHECKLIST and NORMS details survive public_event.
- case_retrieval comment: the rate is 17-20 chunks/s (journal: 320 in 16.2-19.4 s), not 33, so WARM_LIMIT_S covers about 3000 of the 5000 chunks allowed.
Verified:
- Each of the 4 mutants now fails a test: streams ignores answer_now, no prewarm call, prewarm ignores the flag, no public details.
- In the first draft the streaming test sat in test_runs, whose ScriptedModel yields one delta, under NARRATION_CHARS, so the mutant survived. It was moved to test_progressive with the Writing model.
- ruff clean.
- Full pytest: 828 passed, 7 failed (the known dart/admin-dist ones), 19 skipped. test_qseries_place was ignored (fcntl, Linux-only).
Lessons:
- The audit was right that the earlier compression had dropped substance, beyond the 4× duplicates. Restored the reasons and fixes, among them the observational judge, Caddy HTTP-01, RFC034 identity, the 5 s-slice starvation reason, the p95 over refusals, and the CRLF evidence.
- Added: not "verified in production" until a real run fires it; no benches on production while preview sessions are active; answerNow fires at the 3rd refusal; the server source durability risk.
- Now 163 lines, 3327 tok, all budget rows ok.
Memory note paperagent-fixes-20261112 records the audit facts.
Open (needs the user):
- Durable home for the server source: the scratchpad git has no remote (rfc/038).
- The reply_provenance repair rate is 3 of 6 in real streamed runs against 0.8 % in evals: investigate.
- Possibly a stop string on <tool_call> during answerNow.

<!-- sinapsi:entry 2026-11-12T16:33 -->
## 2026-11-12T16:33 — Root git (rfc/038 step 1), app release 439eaa6, preview PDF diagnosis, and the page-split fix released as d5cb912

Goal 1: rfc/038 step 1. Daylex/ is now a git repo (no remote, autocrlf input, .gitignore for machine and large files).
- paper_agent_server was added as a subtree carrying the production history.
- Local edits were merged in bc234f9 (canonical.py, language_bias.py, 6 tests). bc234f9 is NOT deployed.
- Commits 87d6f56..14088f6.

Goal 2: release 439eaa6 (typewriter reply, wide column).
- The PWA job hit its 25-min timeout: Chrome hung loading web_compatibility_test, and recover.yml skipped the run.
- A rerun passed in 4m52s.
- Verified live: desktop b1701 on win/mac/linux, signed manifests plus download hashes; PWA b2502, commit 439eaa6, 95 assets match.

Goal 3: the preview participant said the PDF "non si apre, né anteprima né export, solo Modifica" (session …9a0adb4c).
- Cause: agent pages beyond A4. create_document at 14:58 (1723 tok) and update_page at 15:51 (2274 tok, about 1400 words) on a page that holds about 600.
- PdfRenderer then throws PdfLayoutException (the only throw site), so preview and export fail.
- Evidence: the operations.sqlite `requests` table shows 11 text-only /v1/documents/review calls per edit, spaced 0.4/0.8/1.6/3.2/6.4 s. That is Riverpod 3 defaultRetry (1+10). The review with the PDF never arrived.
- runs.jsonl stores only counts; the API and Caddy keep no access logs.
- My earlier claim that the preview showed a ProviderException stack trace was REFUTED by a test: errors via `.future` arrive unwrapped.

Goal 4: the fix, client d5cb912, released with the user's OK.
- PageFitter (render/page_fit.dart) asks the renderer itself whether a page fits and splits overflowing pages. Order: whole blocks, then sentences, then words, list items or table rows. A heading is kept with the next block; a cover continues on standard pages; no text is lost. About 125 ms for the page in the validation sample.
- DocumentToolExecutor: handlers are now async. _Run.apply fits pages after the edit (edit plus splits are one undo step) and tells the agent the new numbering. create_document opens a fitted document. A block that cannot be cut makes the edit fail, with nothing applied.
- ToolHost.fitPages is backed by pageFitProvider (isolate).
- documentPdfBytesProvider has retry null.
- Preview: "Dividi le pagine troppo lunghe" button in the error state and next to the outdated pill.
- Export toasts now carry describePdfFailure instead of "errore imprevisto".
- Verified: flutter analyze --fatal-infos clean; flutter test 372 passed, 4 skipped. New tests: page_fit_test (8), agent_page_fit_test (4), pdf_failure_test (3).
- Live: desktop b1801 on all 3 platforms, PWA b2601, commit d5cb912, 95 assets match.

Open:
- The preview participant's two existing documents need the preview button (no automatic repair).
- The server docsim twin does not simulate splits (contract unchanged, since the test hosts use identity).
