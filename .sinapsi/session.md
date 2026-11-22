# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (124 lines, ~4133 tokens) to archive/session-0024.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0024.md is the LATEST and the only one usually worth opening. -->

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

<!-- sinapsi:entry 2026-11-21T23:25 -->
## 2026-11-21T23:25 — Maintenance exempts named holders (server ab39302, production 6133b67ddb8e): allowlisted accounts use the agent and other sessions receive the maintenance response; the public status never names the exempt

Goal (user, 22-11): put the agent/API back online so the team can use the app, while other preview sessions continue to receive the maintenance response.
Found: maintenance was one switch — `caller` refused POST runs/review/attachments with 503 to every caller (host token
included); the app only shows a banner from presence/status. No per-key exemption existed, so a server change.
Change (server ab39302 on branch maintenance-exempt-20261122 from 921d887):
- OperationsStore: `control()` is the switch as set (exempt included, used by the admin overview); `status(holder)`
  is what a caller sees, never naming the exempt, open for an exempt holder; `maintenance(enabled, message, exempt)`
  checks each holder has an active key (KeyError → 404 "Utente non trovato: X."), audits the list, clears it on off.
- app.py gate: `store.status(holder)`. operations_api: Maintenance.exempt (≤ 20); presence passes the holder through
  an internal `service()`; the public GET takes no holder. I first added `holder` to the GET's signature — that is a
  query parameter anyone could probe; reverted before commit, and the test now asserts `?holder=` still says
  maintenance.
- deploy/maintenance.sh: `on MESSAGE [EXEMPT_HOLDER...]`, prints the switch as set and the public status.
Verified: new test fails without the gate change (exempt run 503) and without the probe guard; 1320 passed, ruff
clean. Rollout: the auto-mode classifier denied the first attempt; the user confirmed explicitly; rollout-api.sh
installed 6133b67ddb8e at 23:23:12 UTC (preflight: live == f184cf9, 3 files differ, activeRuns 0; admin 200).
/usr/local/sbin/daylex-maintenance replaced by the new script (750 root:root, same sha256 as the repo's). Then
`daylex-maintenance on "<same message>" u_b885f2a9… u_a42ebdd2…` (allowlisted test accounts). Public status from outside:
maintenance true, same message, no exempt list; `?holder=u_b885…` probe still true. LLM answered. Root: merge
a478a8f, src/server == ab39302, `python check.py` exit 0. Host and scratchpad temp files removed.
Open: the user has not yet confirmed a run from an allowlisted app session; Monday's timer turns maintenance off and clears the list.

<!-- sinapsi:entry 2026-11-22T12:57 -->
## 2026-11-22T12:57 — Maintenance ended early at the user's request (22-11 ~12:57 UTC): Daylex open to every user, Monday's maintenance-end timer retired

Goal (user, 22-11): «rimetti tutto online disponibile, senza distinzione di utenti» — end the maintenance for everyone.
Done on the host (production 6133b67ddb8e, no code change):
- `sudo /usr/local/sbin/daylex-maintenance off`: the PUT reply was maintenance false, exempt [] (off clears the list).
- daylex-maintenance-end.timer and .service (Mon 08:30 UTC one-shot PUT enabled:false) disabled with --now, unit
  files removed, daemon-reload. Its job was done, and left armed it would have silently ended any maintenance
  someone turns on before Monday.
- daylex-vm-stop.timer left as is: it still stops the test VMs Mon 23-11 08:25 UTC.
Verified: public https://api.daylex.it/v1/client/status from outside → maintenance false, empty message; local
/health source 6133b67ddb8e, activeRuns 0; llama /health ok; admin_audit's last row is `maintenance:False`;
list-timers shows only daylex-vm-stop.
Open: nothing for this; apps drop the banner at their next status check (or restart).
