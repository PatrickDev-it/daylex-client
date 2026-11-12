# Session log

Operational changelog: one entry per patch, as an **excursus of 20-30 lines** — goal, what
changed, what was verified with which command, what is open. Chronological, append-only,
never rewritten. The eloquent current state lives in the handoff and the overall in the
summary; an entry is the story of one patch, not a document about the project.

**Sinapsi writes this file — you do not.** Entries are appended by the closing tool of a
patch; past its line or token budget the whole log moves to `archive/` and a fresh one
starts holding the most recent entries, which then slide out one per new patch. That
overlap is deliberate: the next session opens mid-thread instead of on a cut. Editing this
file by hand breaks the slide, and the guard hook refuses it.

<!-- The first close writes the first entry. -->

<!-- sinapsi:entry 2026-10-24T00:05 -->
## 2026-10-24T00:05 — Phase A: six server fixes (deadline from notification, reserved gate on add_page, matrix note, DI_OPPOSITION regex, DONE after norms error, llama timings) shipped to the API

Goal: fix six defects found in the server review (phase A), with tests, and install them on the server by restarting only the API.
A1 terms.py/router.py/admission.py: "notificato ieri/oggi/N giorni fa" now dates the notification from the run's today; computed_deadline takes today. Labour detection deliberately broad (no feriale suspension → earlier, safe deadline).
A2 dispatch.py/gates.py: an add_page merged into the document ("joins") now goes through the reserved-content gate.
A3 pipeline.py: _matrix_of saves the matrix note only when no precedent failed.
A4 terms.py: DI_OPPOSITION anchored with \A, no catastrophic backtracking on long text.
A5 runs.py: _end wraps _norms in try/except; DONE always reaches the app; metrics.norms = "failed".
A6 llm.py/runstate.py: Timings(cached_tokens, prompt_ms, predicted_ms) parsed from llama-server's usage chunk (shape verified live); RunMetrics sums them; run log adds cachedTokens/promptMs/predictedMs only when present.
Tests: tests/test_fix_phase_a.py, 20 tests, each fails without its fix. Full suite 324 passed, 3 xfailed; ruff clean.
Golden vs HEAD baseline: only the new phase-A cases differ. Sweep: 3 runs differ, all edge:deadline "notificato ieri" → now "notifica del 05/10/2026 ... scadenza 16/11/2026" (14/11 Saturday → Monday). Intended.
Deploy: sha256 dry run showed exactly the 9 files; streamed tar over ssh into /opt/paperagent/src (no /tmp files), install.sh API steps (copy, pip --no-deps, pip check, chown), restart paperagent-api at activeRuns=0. /health source 4de719de9008 = local. LLM untouched, Daylex ON.
Not verified live: A6 fields — no real run since the restart; the first run's log line should carry them. Evals not run on the server (would leave evals/out files and take GPU slots).
Also: deleted the authorized /tmp leftovers on the server (pa-src-fix*, pa-sync-1023, .nothing) after lsof showed nothing using them.
Open: SSH hardening blocked by the permission classifier; plan presented, awaiting the user's explicit go-ahead and key-only confirmation. gates._deadline refusal text still says "con sospensione feriale" (out of scope).

<!-- sinapsi:entry 2026-10-26T15:19 -->
## 2026-10-26T15:19 — App: a new chat starts clean (no default document); session isolation proven at request level; idle freeze not reproduced

Goal: three UI bugs reported by the user, one at a time: (1) the app blurs/freezes after long idle on Mac/PC;
(2) a new chat always starts with the "Q3…" file attached; (3) the agent cites facts from earlier chats.
Bug 2 — root cause: paper_agent/lib/ui/chat/new_chat_view.dart defaulted `picked` to the project's first
document (`?? ws.documentsIn(project.id).firstOrNull`). Fix: `_documentId` starts null and `picked` is only
what the user chose. Guard: test/session_isolation_test.dart, 2 tests (hint shows "no document"; two new
chats send AgentRequests with document null, empty history, distinct sessionIds via a recording MockAgentClient).
Both tests FAIL with the old line re-inserted (Actual: PaperDocument) and pass with the fix.
Bug 3 — investigated end to end, no mechanical leak: app requests are thread-scoped (history, document,
draft attachments moved not shared); server scopes sessions as holder/uuid, fascicolo per session, library
read-only, playbooks static, run log metrics only; live llama test on one slot (cache_prompt, 3146 cached
tokens) answered "NESSUNO" 6/6, positive control recognised the fact. Most likely carrier: the default
document of bug 2, whose full JSON went into every new chat. No server change made.
Bug 1 — not reproduced on Windows: minimize/restore, monitor off/on, hidden/minimized resizes all redraw,
no hang events, idle CPU 0, memory stable. Needs the user's exact conditions (OS, sleep/lock, monitors).
Verified: flutter analyze "No issues found"; flutter test 212 passed, 1 skipped.
Test trap: enterText does not rebuild, so the send button stays disabled until a pump().
Open: bug 1 conditions; optional prompt rule "no memory of other conversations" (changes the cached shared
prefix, needs server deploy); whether demo participants should start without the demo workspace.

<!-- sinapsi:entry 2026-10-26T16:06 -->
## 2026-10-26T16:06 — App: window no longer stays frozen and blurred after screen lock, sleep or long idle (lifecycle stuck hidden → input/wake recovery)

Goal: user bug 1. After a lock, sleep or a long background stretch the app window stays blurred and deaf to
mouse and keyboard on both Mac and Windows; waiting does not help and there is no message.
Cause: the engine left the app in lifecycle hidden with frames disabled, and never sent "visible" again.
- macOS: unlocking with the app in front sends no occlusion "visible" (flutter#190435 only covers becomeActive).
- Windows: same symptom; trigger not reproduced here.
Changes:
- lib/core/platform/frame_recovery.dart: wraps the app. Any mouse, key or runner "visible" signal seen while
  hidden/paused proves the window is back. It pushes "resumed" through the engine's own lifecycle channel and
  forces a frame.
- Every lifecycle change, wake signal and recovery goes to %APPDATA%\PaperAgent\logs\window.log (macOS:
  ~/Library/Application Support/PaperAgent/logs), via diagnostic_log.dart (256 KB, rotates to .1). The log also
  records any frame not built/shown within 5 s, to tell an app stall from a screen stall.
- appDataDir() in user_dirs.dart is the one source for the app folder (LocalStore uses it, same path as before).
- Windows runner (flutter_window.cpp/.h, CMake wtsapi32): unlock, session connect, resume, display on and
  display change → ForceRedraw + "visible", skipped while minimised.
- macOS runner (MainFlutterWindow.swift WindowWake): screensDidWake, didWake, session active, screenIsUnlocked,
  occlusion uncovered, screen/backing changes → "visible". NOT compiled: no Mac here.
Verified:
- test/frame_recovery_test.dart: the stub failed 3/4, the fix passes 4/4.
- Full suite "+216 ~1: All tests passed!", flutter analyze clean, flutter build windows --release OK.
- Release exe: native signals reach Dart; minimised → nothing sent.
- Engine forced hidden with the window on screen: a keypress, or the runner's unlock, logs "recovered from
  hidden" → resumed, with no "no frame" line. After the sequence the hover probe still redraws.
Open: the Mac build, and the real Windows trigger. Ask beta testers for window.log.

<!-- sinapsi:entry 2026-10-26T16:13 -->
## 2026-10-26T16:13 — Bug 3: SESSION_SCOPE rule in SYSTEM_PROMPT (no other chats/clients/cases), API deployed, source 1ac087967f70

Goal: beta testers reported the agent citing memories or facts from earlier chats (bug 3, authorized "si puoi").
Prior audit: the model receives only SYSTEM_PROMPT, this draft's history and the message (admission.py); no
cross-chat memory exists in requests, server scoping or the slot cache.
Change: paperagent_server/context.py gains SESSION_SCOPE, a static "Memoria della conversazione" section,
interpolated into SYSTEM_PROMPT after "Lingua e ambito". It says the model knows only THIS conversation,
must never cite other chats, participants or projects, and asks the user or writes a visible placeholder otherwise.
It stays static, so the shared prompt-cache prefix stays byte-identical for every user.
Test first: tests/test_session_scope.py failed with ImportError (no SESSION_SCOPE), passes after (2 passed).
Clone (scratchpad server-git): 4 failed / 322 passed, the same 4 fail on the base commit (test_protocol needs
../paper_agent Dart files, absent in the clone). Real tree: 326 passed, 3 xfailed; ruff clean. CRLF kept (350/350).
Deploy: sha256 dry run, only paperagent_server/context.py differs (tests are never installed on the server).
Streamed it with tar --no-same-owner; install.sh API steps with pip TMPDIR under /opt/paperagent (removed);
activeRuns=0 guard before rm and before restart; restarted paperagent-api only.
Verified: /health source 1ac087967f70 equals the locally computed hash; journal clean; installed module has
the rule in SYSTEM_PROMPT; paperagent-llm ActiveEnterTimestamp unchanged (2026-10-23 21:22:57 UTC).
Language bias not rebuilt: the rule adds only Italian words, and "chat" was already in the prompt.
Behaviour probe (tunnel to llama-server, temperature 0, two trap questions): the old prompt already refused in
an empty chat; the new one refuses explicitly ("Non ho memoria di altre conversazioni"). The defect was not
reproduced; the likeliest channel was bug 2's stale "Q3" attachment in new chats (fixed in the app).
Rollback: put back git show HEAD:paperagent_server/context.py from the clone, same steps; old source 4de719de9008.
Open: demo removal (authorized), the app rebuild/redistribution, the Mac compile of the Swift runner.

<!-- sinapsi:entry 2026-10-26T20:44 -->
## 2026-10-26T20:44 — App: first launch starts empty; the demo older versions saved goes away unless worked on (ADR-0002)

Goal: the user wants a fresh install to show only the user's own work, with no default demo, and installed
clients upgraded safely ("buon meccanismo sostenibile ... recovery anche ad aggiornamenti futuri").
Changes in paper_agent/:
- first_run.dart: firstRunWorkspace, one empty project named by l10n firstProject (Generale / General).
- legacy_demo.dart: the old demo's fixed ids and original names; withoutUntouchedDemo keeps chats written in or
  renamed, documents edited or used by a kept chat, projects renamed or non-empty, and all of the user's work.
- workspace_repository.dart load(): cleanup only on a valid index; recovery (.bak / loose files) keeps everything.
- chat_archive.dart deleteDroppedDemo, called in AgentController._restoreChats: chat files of dropped demo ids
  only, so the "each file on disk has one owner" architecture test still holds (the repository deletes none).
- demo_content/demo_chat/demo_workspace deleted; tests use test/demo_fixture.dart (demoOverrides, seedDemoChat).
- docs/adr/ADR-0002-primo-avvio.md written; ADR-0001 test line updated.
Tests first: first_run_test.dart 8 tests, incl. "a demo chat or project the user only renamed stays", which
failed before the rename rule (only the first-run project remained), and a guard that fixture ids = app ids.
Verified: flutter analyze "No issues found!"; flutter test --exclude-tags live: +223 ~1 All tests passed
(baseline +216 ~1). Line endings compared byte-wise with the backup: unchanged.
Open: the user must rebuild/redistribute the app; orphan snapshots of dropped demo chats wait on ADR-0001 #5.

<!-- sinapsi:entry 2026-10-26T20:48 -->
## 2026-10-26T20:48 — Server: OCR note rendered calm for the model, prompt flags figures only on contradiction (rfc/002, V10) — deployed 44a06de46acc

Goal: one layer of the over-verification diagnosis. The OCR card note "N pagine lette con OCR (cifre e nomi
da verificare)" under ATTENZIONE, plus the prompt line "se una cifra o un nome sembrano incoerenti, segnalalo",
made the model hedge correct figures and re-read pages it already had.
Experiment (reread_e2e, 3 conversations x 6 turns, same server): caveated turns 9/18 (V0b) / 6/18 (V0c) -> 1/18
(V10); follow-ups with a caveat 6/15 -> 1/15; hedges 18 -> 1; follow-up median 22.6 s -> 17.5 s; facts 42/42.
Change (fascicolo.py, context.py, CRLF kept):
- _OCR_NOTE is the one wording of the stored note, still sent to the app (agent_protocol.dart) and counted by
  runs.py ("OCR"); _card_line renders it for the model as "· nota: ... riporta cifre e nomi come sono; segnala
  solo un contrasto tra due punti del fascicolo", apart from real warnings; cards saved before benefit too.
- SYSTEM_PROMPT: flag a figure or name only when two points of the case file contradict each other.
Tests first: tests/test_ocr_note.py, 2 of 3 failed before (the contract test passed, as intended).
Verified: full suite 329 passed, 3 xfailed; ruff clean; sha dry run: package diff = the 2 files.
Deploy: originals backed up to /opt/paperagent/backup/v10-20261026-2047; activeRuns 0; paperagent-api only;
/health source 44a06de46acc = local _source_sha(); paperagent-llm untouched and active.
Autonomous deploy under the user's standing authorization (measured gain, no regression).
Open: field measure from run logs; V4 confirmation still running.

<!-- sinapsi:entry 2026-10-26T23:29 -->
## 2026-10-26T23:29 — Server: consultations sized to the room left + stop on re-sent gate-refused calls (rfc/001, V4) — deployed 0f22ab6e323e

Goal: the second layer of the over-verification diagnosis. The gate reserved every consultation at its cap
(CONSULT_CHARS), so once less than one cap was left every consultation was refused while the tools stayed offered:
11/11 refused in long_precedent V0b, each a lost step and a "you lack something" signal.
Change (CRLF kept): RunState owns CONSULT_MIN=1500, consult_left/can_consult/consult_budget; the scheduler offers
WRITING_TOOLS when no answer fits; the gate admits the k-th consultation while k*MIN fits; dispatch clips the
answer to the room left; CONSULT_CHARS removed.
Confirmation (2 repeats per arm, same server): long memo checks C0 95/110 -> C4 101/110 (pass 4/10 -> 7/10),
wall ~1240 -> ~1066 s, consultations attempted/refused 28/28 -> 0/0; fascicolo facts 126 -> 121/126, the 5 being
one turn where the model rightly said the fixture's 22/04/2024 deadline has passed (date drift, not V4).
It exposed a loop: 2/10 C4 long runs sent one identical insert_block 12 times, refused no_document each time, to
the step limit. REPEAT only reads executed calls, so gate refusals could repeat forever (also in production after
consult_closed). Fix: gates.FINAL (gates without a budget, minus IDLE) + final_refusal(p) key (name, args json,
message); dispatch counts RunState.looped when a step only re-sends the last step's final refusals; runs.py ends
STUCK at MAX_REPEATS. Budgeted gates excluded so a draft re-sent until its review budget is spent still passes.
Tests first: test_a_call_a_gate_keeps_refusing_stops_the_run failed before (outcome done after 8 refusals), passes
after; test_a_refused_call_that_changes_is_not_a_loop guards the other side.
Verified: full suite 333 passed, 3 xfailed; ruff clean; sha dry run: package diff = exactly the 5 files.
Deploy: originals in /opt/paperagent/backup/v4-20261026-2327; activeRuns 0; paperagent-api only; /health source
0f22ab6e323e = local _source_sha(); paperagent-llm untouched. Cleanup: exp uvicorn killed by pid,
/opt/paperagent/exp removed, local scratch v4/ v10/ evtest/ removed. /tmp/expr belongs to trainer: left alone.
rfc/001 ACCEPTED with the confirmation numbers. Open: no live end-to-end run of the loop stop in production.
