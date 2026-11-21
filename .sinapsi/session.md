# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (124 lines, ~4133 tokens) to archive/session-0024.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0024.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0024.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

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

<!-- sinapsi:entry 2026-11-21T20:57 -->
## 2026-11-21T20:57 — rfc/053-055 built and verified, not released: the app trusts its own roots, PaperAgent renamed (host migrated, update tested in VMs), the agent styles the PDF; style schemas freed from llama's property order

Goal (user, 21-11): no action from preview participants for the TLS root problem; remove PaperAgent everywhere; every part of the
PDF customisable by the agent, with no fixed blue band.

What changed since the 15:08 browser release:
- rfc/053 (client 65e3f7d): the app carries ISRG Root X1 and X2 besides the system's roots.
- rfc/054, renaming PaperAgent to Daylex:
  - client 9eb4439, d690316 and 78e93b6: package and executables, a paper_agent launcher for old installs, a
    one-time data move, the bundle id it.daylex.desktop;
  - server a72eb9a and ea28113: daylex_server and deploy/rename-host.sh;
  - host migrated at 16:50 UTC after two rehearsals; production runs 433fb3d1bd17.
- rfc/055, the agent styles the document (client 04b38bd and 7e4db9b; server b09ddd8, 90a199e and 490b9a8): bases
  legal and report, page, roles, per-block style, header and footer, inline emphasis, embedded fonts; three tools
  set_style, set_header_footer and format_block, offered only to an app with documentStyle.
- Linux VM bug: the data folder ~/.local/share/daylex already existed (it holds the installed app), so the move never
  ran. The new data folder is ~/.local/share/it.daylex.desktop, named by one constant `appId` (client 78e93b6), with a
  test that fails without the fix. Release notes are in 6226a32.
- Evals: the candidate lost margins in 8/8 runs. Cause: llama-server's tool grammar writes declared properties only
  in declared order, so «laterali» gave `left` and never `right`. Probes with one variable changed:
  - margins: declared sides 6/20, Word's order 19/20, no declared sides 20/20;
  - format_block: «centrato e in grassetto» 0/4, and an unasked border was added;
  - page: «piè di pagina e orizzontale» 2/4.
  Fix (server e323105 and f184cf9, client c9e4171 and ef24e5f): a style and the page declare no properties. Their
  fields are named in generated prose, and gen_dart emits them for the app's contract test. A new eval scenario,
  firma_a_destra, covers it.

Verified:
- Server: pytest 1319 passed, 22 skipped. Client: flutter test 806 passed, analyze clean, gen_dart --check exit 0.
- New tests fail with the old schema (mutation runs).
- Evals with the real model:
  - f184cf9 (b1cdfe3e0e77): firma_a_destra 6/6 (0/6 before), stile_documento 6/6 (0/6 on margins), carta_intestata
    6/6; page probe 12/12; margins 20/20.
  - Full suite on e323105: 27/29 perfect. Its two misses (crea_diffida «recipient», scadenze_excel «xlsx only») use no
    style tool and also failed before the fix. Baseline 433fb3d1bd17: 50/56.
- Update from 2901 verified in the Windows 11 and Ubuntu VMs. The Windows first start takes 27 s (Defender on unsigned
  executables).

Cleanup done: eval units stopped, token copy shredded, VM migration files and the app process removed, subst X: removed.

Open: everything awaits the user's OK (server rollout, client release, schema/prompt change).

<!-- sinapsi:entry 2026-11-21T22:51 -->
## 2026-11-21T22:51 — Released with the user's OK: server f184cf9 (b1cdfe3e0e77, rfc/055 + field order) at 21:46 UTC and app v0.1.0-b3201 (client main cf25b47: rfc/053 roots, rfc/054 Daylex everywhere, rfc/055 page) at 22:45 UTC; root merged, tripwire names PaperAgent, adr/019 archived

Goal: the two steps the user approved — install server f184cf9 in production, then publish the client branch
daylex-20261121 as the next app version — and the root bookkeeping after them.

Server: rollout-api.sh (copied from f184cf9) on the git-archive bundle; it printed "API source installed; rollback
directory: /opt/daylex/api-backups/daylex_server.20261121T214624Z". /health source b1cdfe3e0e77, activeRuns 0 before;
/admin 200 locally and on admin.daylex.it (/admin/ is a 401 API route, /health is not public: 404 as before);
maintenance still on.

Client: PR #4. First CI: web failed to compile — rfc/053 moved update_source.dart onto http_transport.dart, whose
web branch (Fetch adapter) named only the Authorization header; `HttpHeaders.cacheControlHeader` missing. Reproduced
locally with `flutter build web --release --no-pub` (same single error), fixed in 3f4cd15 (adapter names
cache-control; import blank line restored), build web OK, update_test 31/31. Second CI: macOS failed at
`hdiutil verify` with EAGAIN on the fresh DMG (first time; the two earlier Mac package failures had other causes);
one rerun of the job passed. Squash-merged as cf25b47 with --match-head-commit. Desktop and PWA publish workflows
green; manifests serve b3201 on windows/macos/linux (published 22:45:09 UTC, 8 note lines); each archive downloaded
and matched size and sha256 (a first MISMATCH was my check: Windows python printed CRLF into the expected hash).
GitHub release v0.1.0-b3201 is Latest.

Root (master): src/server merged from daylex-server-20261121 (tree == f184cf9, then 921d887 after a ruff I001 fix in
tests/test_document_style.py that check.py caught); src/client == client main cf25b47 (tree diff empty). check.py:
one case-insensitive pattern `paper_?agent` replaces the three paper_agent alternatives; it flagged README's
`paperagent_server/` (the old pattern missed it), fixed; KNOWN is now only deploy/rename-host.sh until 28-11.
`python check.py` exit 0 (ruff, 1319 passed, gen_dart --check, tripwire 0). adr/019 archived (archive/adr-0001).
rfc/053-055 marked RELEASED; rfc/053 records the web compile miss; lessons: build web after touching a file behind a
conditional export. Cleaned /tmp/daylex-rollout-f184cf9 and the scratchpad bundles.
Open: Monday maintenance end and VM stop; launcher removal after the heartbeat; rename-host.sh after 28-11.
