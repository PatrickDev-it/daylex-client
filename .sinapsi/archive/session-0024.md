# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (198 lines, ~4581 tokens) to archive/session-0023.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0023.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-20T22:41 -->
## 2026-11-20T22:41 — rfc/051 W1: every PDF the client renders, preview included, is PDF/A-1b; veraPDF 1b passes 129/129 rules on 8 samples; local, NOT committed

Goal: make every PDF the Daylex app exports PDF/A-1b (PCT, PAT and PTT accept it), verified by veraPDF flavour 1b, with the preview and the export staying one PDF.
Where: client worktree <scratchpad>\client, branch security-client-20261120; touched only render/, assets/icc, the pubspec asset entry and tests.
Changed:
- render/pdfa.dart (new): newPdfaDocument is the one place a pw.Document is made; header 1.4 with a plain xref (no object or xref streams), catalog /Version removed, Info and XMP written from one set of values (part 1, level B), GTS_PDFA1 output intent with sRGB2014.icc, OpaqueImage flattens alpha on white and re-encodes CMYK JPEG as RGB.
- render/pdf_renderer.dart: PdfFontSet.colorProfile (loaded from assets/icc), render() uses newPdfaDocument, images go through OpaqueImage.
- assets/icc/sRGB2014.icc (ICC registry, unchanged, SHA-256 384b832d...) and LICENSE.txt ("without restriction"); pubspec asset line.
- test/pdfa_test.dart (19 tests, one writes the samples when PDFA_SAMPLES_DIR is set), test/pdfa_samples.dart, 4 small image fixtures.
Public pdf API only: analyze.py makes implementation_imports fatal, so unexported types are reached by subclassing PdfInfo and PdfMetadata and by dynamic access; a package upgrade that breaks them fails the tests loudly (StateError on an unknown date format).
Verified:
- veraPDF 1.30.4 --flavour 1b: 8 samples COMPLIANT, 129 passed, 0 failed (every-block, accents-symbols, long-20-pages, untitled, portrait-and-landscape, three large-image files). The pre-change output failed 11 rules.
- pdfa_test.dart: 19 pass; run against the pre-change renderer 14 fail (the font test passes there too: the package already embeds fonts).
- Existing PDF tests pass (renderer, failure, page_fit, agent_page_fit, italian_pdf_review, web_compatibility).
- analyze.py: no issues. test.sh: 405 passed, 4 skipped, 1 failed: add_files_test (maxAttachmentBytes), attachment_files.dart edited by someone else, not PDF code.
- Text extraction identical to the pre-change PDFs on all 4 samples (PyMuPDF).
Cost, 20 pages of text, interleaved, three runs: median 35.8/47.0/38.7 ms before, 29.0/37.6/33.2 ms after; file 58,639 to 64,137 bytes. With small images +4.5 to +6 ms. 20 pages of 1600x1000 PNG: 3021 to 2850 ms (the package's PNG decode dominates, already so), 1.36 to 0.84 MB. JPEG 20 pages: 39 to 37 ms.
Open: not committed; the renderer only makes portrait A4 (landscape is covered through newPdfaDocument); emoji and CJK have no glyph in Inter, as before; a CMYK JPEG comes out 1 px smaller and re-encoded.

<!-- sinapsi:entry 2026-11-21T02:30 -->
## 2026-11-21T02:30 — rfc/051 implemented locally (read everything, chunked uploads to 2 GiB/50,000 pages, app writes 9 formats + PDF/A-1b) and measured with evals: 50/52 vs baseline 43/52; production in maintenance until 23-11 09:30; NOT committed

Goal: carry out the rfc/051 decisions the user accepted on 20-11 (writing in the app, PDF/A-1b, validators, R2 dependencies, global caps only, files beyond 10,000 pages, the court rules), then measure with evals before any release. On 21-11 the user also asked for maintenance until Monday 09:30.
What changed, all local and uncommitted in the session scratchpad worktrees:
- Server (security-server-20261120): 36 files modified and 4 new (casefile/guard, formats, mail, markup).
  - R0 sniffing and ZIP/XML guards; R1 and R2 readers; chunked uploads.
  - kit/limits: 2 GiB per file, 64 MiB inline, 8 MiB per chunk; MAX_PAGES 50,000; BodyBudget; per-page source route.
  - export_file(format) with tools.EXPORT_FORMATS and the format gate.
- Client (security-client-20261120): features/document/export with docx/odt/rtf/txt/md/html/xlsx/ods/csv writers, PDF/A-1b, chunked upload, attachable types generated.
- Fixes found by the evals:
  - document_review protects legal Latin and abbreviations only inside the whole expression. «pro tempore» and «sig.ra» blocked every export, in production too since 04-11.
  - New gates.Kind.EXPORTED, an IDLE refusal: the same export is refused while nothing has modified the document.
  - capability._MISSING_OPERATIONS covers whatsapp/sms/telegram, so a WhatsApp request stops at intake.
- Each fix has a test that fails without it (test_document_review, test_export_file, test_tool_contract).
Verified:
- server pytest: 1262 passed, 22 skipped; ruff clean; eol.py ok;
- client: 520 passed, 5 skipped (last full run, earlier on 21-11).
Evals on staging, candidate 8bb19a03eb91 (8798) against production code ed3ca33f5bbd (8797):
- 50/52 perfect and 414/420 checks, against 43/52 and 387/420;
- shared scenarios only: 46/48 and 388/394, against 43/48 and 373/394;
- the new export scenarios: 8/8; intent_stress runtime and holdout: 0 wrong admissions or stops on both sides.
- parere_caparra probe, 6 runs per side: baseline 1/6 stuck, candidate 0/6. Overall 1/8 against 2/10: pre-existing noise, not a regression.
Maintenance:
- PUT /v1/admin/maintenance on production;
- daylex-maintenance-end.timer (OnCalendar 2026-11-23 09:30 Europe/Rome) turns it off and then disables itself.
rfc/051 updated: the exported gate, legal Latin, the eval measurement. The Proposal section was compressed to stay under its target.
Cleanup:
- the candidate unit paperagent-eval-formats is stopped and /tmp/daylex-formats-eval/token.env deleted;
- the rest of /tmp/daylex-formats-eval stays (eval reports).
Open: commit and push, server release (with LibreOffice on the host) and app release, all awaiting the user's OK.

<!-- sinapsi:entry 2026-11-21T03:52 -->
## 2026-11-21T03:52 — Released with the user's OK: server 35e14f3604b3 (rfc/051) with LibreOffice on the host, app v0.1.0-b2501 on Windows/macOS/Linux, root src/client = client main a0e66f8; production still in maintenance until Mon 23-11 09:30

Goal: the user's explicit OK, with any terminal command, for three steps: commit and push, the server release (LibreOffice on the host), the app release plus the root subtree pull.
Server: fafc97d on security-server-20261120, merged into root src/server as b36058d.
- The first staging candidate was patched file by file. Its SOURCE_SHA was 8bb19a03eb91, not the commit's 35e14f3604b3, and only hashing the release bundle caught it.
- I re-staged from `git archive` and re-ran the full eval: 48/52 and 398/420.
- On the shared scenarios: 44/48 and 372/394, against the production baseline's 43/48 and 373/394. First-call prompt sizes were identical, so the gap from the earlier 50/52 is draw noise. Lesson written.
Host: LibreOffice 26.2.6 nogui, olefile and pillow-heif installed (deploy/install.sh).
- formats_host_check.py read real doc/xls/ppt/docx/xlsx/pptx/odt/ods/odp/rtf/eml/msg/p7m/zip/heic/html/xml/csv under the production unit's sandbox.
- Rollout at 21-11 03:13:35 UTC: /health source 35e14f3604b3, activeRuns 0; /admin 200; installed files equal the bundle (only admin_dist differs).
Client, PR #2 (3cda614). CI failed twice on leftovers from the WhatsApp removal:
- the macOS build still signed the deleted Node helper (cbf2f0e), then echoed an unset app_archs (5c1b3fa);
- the web test did not serve assets/icc (cbf2f0e copies the whole assets folder).
release-notes.md still held b2001's list, which every updated computer had already shown, so I rewrote it in 05f53a7: 6 lines, validated by release_notes.read.
Squash merge a0e66f8. Both release workflows (desktop and PWA) succeeded: GitHub release v0.1.0-b2501. The windows, macos and linux manifests at api.daylex.it/updates serve build 2501 with the new notes.
Root: subtree merge a92d913 (git diff HEAD:src/client vs client main is empty). 9b07877 drops the whatsapp_bridge tsconfig line from .gitignore, plus its 36-byte indexer stub.
Verified: root `python check.py` passes: ruff, 1262 passed / 22 skipped, gen_dart --check current against src/client, tripwire 0. CI is green on all five checks.
Memory: rfc/051 Consequences got the release bullet. Lessons got the 21-11 staging lesson and a new section "Appended since 2026-11-21", since the 14-11 section was 1651/1600.
Host scratch: /tmp/daylex-formats-eval rel, p2, base816 and the bundles removed. The reports (p1/evals/out), the logs and base were kept.
Open: the gen_dart header still names paper_agent_server/ (check.py KNOWN); fixing it needs the next client release. Maintenance lifts Monday via the timer.

<!-- sinapsi:entry 2026-11-21T13:45 -->
## 2026-11-21T13:45 — rfc/052 browser built and driven in VMs (Windows 11 WebView2, Ubuntu): 8 UX bugs fixed with failing-first tests; local commit c95b2f2 on browser-20261121, not released; macOS not run

Goal: the integrated browser of rfc/052 (web tabs in the right panel, Italian portals, the user's own logins, Allega),
taken through every navigation path to surface cascading UX anti-patterns, as the user asked (Codex-like panel).
Built in the client worktree, branch browser-20261121: features/browser (engine, live pages, portals, web_address,
page_file) and ui/browser (address bar, host, new tab page, portal dialog, tab view), webview_flutter 4.14.1,
_windows 1.3.1, _wkwebview 3.27.2 pinned. On the user's instruction, GUI tests moved off their PC into one VM per OS on
the GPU host (QEMU, driven over QMP), after an early dev run on the PC used the real %APPDATA%\PaperAgent.
Found by driving the app, each fixed with a test that fails without the fix (proved by cp backup + sed + restore):
- keyboard not back in the prompt after the update gate (UpdateGate gives focus back);
- narrow window: the panel takes the chat's place; a PDF's double extension in the attach name;
- a page that did not open showed a lock and WebView2's error-page title («Errore dell'orologio»);
- WebView2 launched mailto/app links itself then called the page unreachable: the page script hands them to the app;
- the click after the hover closed «Portali» (Flutter SubmenuButton toggles): _ClickSafeSubmenu;
- Linux/web: back, reload and Allega shown dead forever: hidden where pages open outside (kept under missingRuntime);
- gazzettaufficiale.it has no server without www: the unreachable panel offers «Apri www.…» first (wwwAlternative).
Verified: flutter analyze clean; flutter test 672 passed, 7 skipped (Flutter 3.47.9); live in the Windows VM (unreachable,
expired cert, mailto → Outlook, basic auth, persistence across close, PDF attach, narrow snap, Portali → Normattiva,
bare domain → www by keyboard) and the Linux VM (portals and typed addresses open in Firefox; the bar shows only what works).
A suspected «window missing after restart» was the slow first start after install (Defender) plus a second start of the
scratch entry, which skips main.dart's InstanceLock; the real app is single-instance. The VM drivers were fixed: Windows
`app.sh stop` really closes (CloseMainWindow via a /it task), Linux `app.sh start` takes the GNOME session environment.
release-notes.md rewritten for the browser (validated by scripts/release_notes.py). Lessons appended (VM builds, SSH vs
desktop session, Flutter and WebView2 pitfalls, the Windows root store vs Dart TLS); the long 21-11 line re-wrapped.
Open: macOS not run (needs a Mac or a GitHub macOS run, i.e. a push: user's OK); TLS root-store finding awaits the user
and an RFC; audit notes listed in the handoff; VMs still running; the dev run's 218 MB backup in %APPDATA%\PaperAgent.

<!-- sinapsi:entry 2026-11-21T15:08 -->
## 2026-11-21T15:08 — rfc/052 browser released with the user's OK: app v0.1.0-b2901 (client main 816c721, root 7329e5c); real WebKit and WebView2 tested in CI; 2501→2901 self-update verified in the Windows VM

Goal: the user approved points 1 (release the browser) and 2 (a macOS run), asked to stop the test VMs when production returns on Monday, and to delete the 218 MB dev-run backup. Point 3 (TLS root-store fix) was NOT answered: untouched.
- VM stop: daylex-vm-stop.{service,timer} on the GPU host, Mon 23-11 08:25 UTC (09:25 Rome), self-disabling; SSH/QMP paths dry-tested. Backup and seen.json removed from %APPDATA%\PaperAgent.
- macOS run done inside the PR CI (workflow_dispatch only runs from the default branch). New app/integration_test/browser_engine_test.dart drives the REAL engine on pages a local HttpServer serves: title, back/forward, HTML and PDF capture, target=_blank + mailto + Ctrl+T from the page, unreachable port, self-signed certificate, shared login cleared by clearData. release.yml runs it on Windows and macOS (screencapture every 3 s on the Mac, artifact browser-shots-macos).
- What the Mac taught (fixed, commits 22079f5, fea74ea, 50ad86e):
  · ATS blocks http in WKWebView: Info.plist NSAllowsArbitraryLoadsInWebContent.
  · webkit_page.dart: webKitProblem() maps NSURLErrorDomain codes (-1003/-1004/-1005/-1006/-1009 unreachable, -1001 timeout, -1200..-1206 certificate); a refused certificate ends as -999 and is told apart by the host onSslAuthError saw; 102/204 are no failure.
  · onPageStarted arrives late (after the failure): a counter of decided main-frame loads keeps a failed load failed.
  · Root cause of the last failure: `current = current.copyWith(x: await …)` reads `current` BEFORE the awaits; the KVO URL change after a failed load (address null) wrote back the pre-failure state (loading, no problem, empty url). Now _history() is awaited first and an address-less change is ignored.
- Windows: WebView2 reports a refused connection as WebErrorStatus.unknown (measured); webView2Problem() (top-level, @visibleForTesting) maps unknown to unreachable.
Verified: unit test for webView2Problem fails without the mapping (Expected unreachable, Actual other), passes with it; browser_test 46/46; PR #3 CI green on Windows, macOS, Linux, web, updater; integration test 6/6 on WebKit and 6/6 on WebView2.
Released: PR #3 squash-merged as 816c721; run 28 published v0.1.0-b2901 at 15:02 UTC; updates/{windows,macos,linux}.json serve 2901 with the browser notes. In the Windows VM the installed 2501 updated itself to 2901 at launch and showed «Novità di Daylex 0.1.0» (shot scratchpad\upd2901\upd2901a.png).
Root: 7329e5c merges client main into src/client (tree equal to 816c721); `python check.py` exit 0 (ruff, 1262 passed / 22 skipped, gen_dart --check, tripwire 0). rfc/052 status → RELEASED.
Open: TLS decision; gen_dart header fix (missed this release, carry in the next); the audit notes listed in the handoff.
