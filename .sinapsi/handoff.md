# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

Scratchpad = C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\1c816170-7901-4afe-b0ec-5b331b6cc7e4\scratchpad

LIVE
- Production API b1cdfe3e0e77 = server f184cf9 (rfc/051 formats, rfc/054 rename, rfc/055 style tools with fields in
  any order), installed 21-11 21:46:24 UTC by rollout-api.sh. Rollback: the previous package (ea28113,
  433fb3d1bd17) is /opt/daylex/api-backups/daylex_server.20261121T214624Z.
- LLM Qwen3.8-27B b1-7fe450e on 127.0.0.1:8081. The API is on 8787. /health is local only (public 404, by design);
  the admin login page is /admin (200), /admin/ is an API route (401).
- App v0.1.0-b3201 = daylex-client main cf25b47 (PR #4, squash), published 21-11 22:45:09 UTC on Windows, macOS,
  Linux (manifests verified: size and sha256 of each archive) and the PWA; GitHub release v0.1.0-b3201 is Latest.
  It carries rfc/053 (ISRG X1/X2 roots), rfc/054 (Daylex everywhere, data moved on update), rfc/055 (the page is
  the lawyer's), and 8 release-note lines.
- Root repo (local only, branch master): 8bde273. src/client == client main cf25b47; src/server ==
  daylex-server-20261121 921d887 (f184cf9 + a test import order fix; production code unchanged).
  `python check.py` exits 0 (ruff, 1319 passed, gen_dart --check, tripwire 0).
- The host was renamed to daylex-* on 21-11 16:50 UTC. To undo: `deploy/rename-host.sh rollback`; journal
  /var/backups/daylex-rename. Remove the journal, the script and check.py's KNOWN entry for it on or after 28-11.

PRODUCTION IS IN MAINTENANCE until Monday 23-11-2026 09:30 Europe/Rome (user's request).
- Timer daylex-maintenance-end fires Mon 08:30 UTC: it PUTs {"enabled": false} and disables itself.
- Timer daylex-vm-stop fires Mon 08:25 UTC and stops daylex-vm-win and daylex-vm-linux.
- Afterwards: `deploy/maintenance.sh status` should say off and both VM units be inactive; remove those unit files and
  /usr/local/sbin/daylex-vm-stop.

JUST RELEASED — what to watch
- First Windows start after the update takes about 27 s (Defender's cloud lookup of the unsigned new executables,
  under the splash); later starts ~1 s. Authenticode signing removes it.
- The Mac WebKit login move (rfc/054) is unverified on a real Mac; CI unit tests cover the moves.
- The intent_stress eval was skipped: the intent gate code is identical in both trees.
- macOS CI once failed `hdiutil verify` with EAGAIN on the fresh DMG (passed on rerun). If it recurs, retry the verify
  in app/build_macos.sh rather than rerunning by hand.
- Remove the paper_agent launcher and renamed_data.dart once the status heartbeat shows no build ≤ 2901.

WORKTREES (both done; keep until the next change or delete)
- <scratchpad>\client: branch daylex-20261121 (merged; the remote branch still exists on daylex-client).
  app/test_shots/ is untracked VM-only scratch: never commit it.
- <scratchpad>\server: branch daylex-server-20261121 of the root repo, at 921d887.
- Host: /tmp/daylex-style-eval holds the style eval trees and logs (no secrets), gone at reboot; the transient eval
  units daylex-eval (8797) and daylex-eval-style (8798) are stopped, so they no longer exist.

LLAMA TOOL GRAMMAR (rfc/055 addendum, lessons 21-11)
- llama-server builds a grammar from a tool's schema that allows declared properties only in their declared order.
  A field the lawyer names after a later-declared one cannot be written; the model then adds fields nobody asked for.
- An object a lawyer fills in free order declares no `properties`. Its fields are named in the description, generated
  by `_fields_text`, and the app refuses unknown fields by name.
- A tool's own top-level arguments measured fine (12/12 in reverse order).
- To probe: change only the schema, ask the same thing, run at production sampling (kit/llm.SAMPLING) with no thinking.

TEST VMs (GPU host 45.155.175.129, ssh alias trainer; production shares it)
- daylex-vm-win and daylex-vm-linux run until Monday 08:25 UTC. Reach them with `ssh trainer 'ssh vm-win|vm-linux …'`.
  The input helper is ~/vms/qmp.py <sock> click|shot|keys|type.
- Windows VM: Daylex updated 2901 → a pre-release build of b3201 by 2901's own updater (data in %APPDATA%\Daylex).
  ~/vms/win/app.sh install|start|stop|kill|log|shot|click|keys|type. Click the title bar (700,55) before sending keys.
- Linux VM (GNOME on Wayland; xdotool sees nothing, so stop the app by PID): the pre-release build in
  ~/.local/share/daylex/app, data in ~/.local/share/it.daylex.desktop; ~/daylex-linux-0.1.0-b2901.zip and
  ~/install-linux2901.sh re-test the update. The rfc/052 harness is ~/build.sh, ~/app.sh and ~/client.
- A Windows build from the scratchpad path needs `subst X: <scratchpad>\client` (MAX_PATH).

USER'S PC: the installed Daylex is 0.1.0+1301 and cannot self-update. Reinstall it from the v0.1.0-b3201 setup.

KNOWN, NOT DONE
- Browser audit notes from rfc/052, awaiting the user's choice:
  - popups open at (0,0);
  - the toast covers the download bar;
  - a page can be attached twice;
  - WebView2's native dialogs are light;
  - going back reloads the page;
  - two sidebar items can be highlighted at once;
  - session cookies are lost on restart;
  - tab labels shrink from 5 tabs on.
- rfc/051 follow-ups:
  - readers in a child process with RLIMIT_AS;
  - p7m/tsd signatures not verified, no PAdES;
  - no emoji or CJK glyphs.
- rfc/055 follow-ups: a style panel in the editor; paragraph numbering; footnotes.
- Recurring eval misses, before and after:
  - diffida_iban forgets the IBAN;
  - parere_caparra sometimes stops early;
  - crea_diffida «recipient is Edilnord»;
  - scadenze_excel «exported as xlsx only».
- Audit from 20-11:
  - MEDIUM: delete is not erasure; no disk quota; the legacy ~/.daylex/server.json redirects in release builds; data
    at rest is not 0700.
  - LOW: session_id is logged unescaped; the updater uses robocopy /MIR; one release key, with no expiry.
- The grammar engine exits 143 on stop: add SuccessExitStatus=143 to its unit.

AWAITING THE USER'S OK
- rfc/050 F1, the admin key-rotation fix (…\0a0125f9-…\scratchpad\repo, uncommitted), the browser audit notes.

RULES
- Sinapsi: never open .sinapsi/ by path; use read_doc/write_doc, and new_doc for RFCs and ADRs; ADRs are superseded,
  never edited; end_task last.
- Push, releases, LLM or prompt changes (tool descriptions and schemas included), external data flows and TLS or
  security boundaries need the user's OK. A merge to client main publishes the app (desktop and PWA).
- GUI tests NEVER on the user's PC: only in the VMs or CI.
- Stop processes by PID or unit, never `pkill -f` (`-x` is fine). Detach with `setsid nohup … </dev/null &`, and pass
  </dev/null to the local ssh.
- Flutter is pinned at C:\Users\Patrick\AppData\Local\Daylex\toolchains\flutter-3.47.9\bin. No dart format on edited
  files; keep each file's width. After touching a file behind a conditional export (http_transport.dart and the
  like), run `flutter build web --release --no-pub` locally: analyze and tests see only the dart:io branch.
- Files are LF, except runs.py and runstate.py (CRLF). Windows python prints CRLF: `tr -d '\r'` before comparing.
- Prove each test fails without its fix. Restore a mutated file from its cp backup, never from git.
- release-notes.md is rewritten at every release: Italian, 1-12 lines, ≤ 220 chars.
- Stage an eval from `git archive` of the commit to release, and compare /health `source` before the rollout.
- Root syncs: `git merge --no-ff -X subtree=src/client daylex-client/main` and
  `git merge --no-ff -X subtree=src/server <server branch>`; then `git diff --stat <branch> HEAD:src/<area>` must be
  empty and `python check.py` exit 0.
- Reply to the user in Italian.
