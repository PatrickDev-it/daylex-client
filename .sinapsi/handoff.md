# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

Scratchpad = C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\1c816170-7901-4afe-b0ec-5b331b6cc7e4\scratchpad

LIVE
- Production API 6133b67ddb8e = server ab39302 (f184cf9 + maintenance exemptions), installed 21-11 23:23:12 UTC by
  rollout-api.sh. Rollback to b1cdfe3e0e77 (f184cf9): /opt/daylex/api-backups/daylex_server.20261121T232312Z.
- LLM Qwen3.8-27B b1-7fe450e on 127.0.0.1:8081. The API is on 8787. /health is local only (public 404, by design);
  the admin login page is /admin (200), /admin/ is an API route (401).
- App v0.1.0-b3201 = daylex-client main cf25b47 (PR #4), published 21-11 22:45:09 UTC on Windows, macOS, Linux and
  the PWA; GitHub release v0.1.0-b3201 is Latest. It carries rfc/053, rfc/054, rfc/055 and 8 release-note lines.
- Root repo (local only, branch master): a478a8f. src/client == client main cf25b47; src/server ==
  maintenance-exempt-20261122 ab39302. `python check.py` exits 0 (ruff, 1320 passed, gen_dart --check, tripwire 0).
- The host was renamed to daylex-* on 21-11 16:50 UTC. To undo: `deploy/rename-host.sh rollback`; journal
  /var/backups/daylex-rename. Remove the journal, the script and check.py's KNOWN entry for it on or after 28-11.

MAINTENANCE until Monday 23-11-2026 09:30 Europe/Rome (user's request), WITH EXEMPTIONS (user, 22-11)
- The switch exempts u_b885f2a9229844b5a2242866de33e31e («The CTO», macOS b3201, most likely the user) and
  u_a42ebdd2d61e418db5faa6bb47115f31 («the CEO», macOS b2001). They run the agent and their app shows no banner.
  Lawyers (Matteo Falconi, Marcello Anastasio, angelo santoro) see «Daylex è in manutenzione…» and get 503 on runs,
  reviews and attachments. The public status never names the exempt and takes no holder (`?holder=` is ignored).
- Set with `sudo /usr/local/sbin/daylex-maintenance on MESSAGE [EXEMPT_HOLDER...]` (installed = deploy/maintenance.sh
  of ab39302, 750 root:root); `… status` shows the public view; the PUT reply and the admin overview's `status` show
  the list. An unknown or revoked holder is refused (404). Turning it off clears the list.
- The admin console's maintenance toggle sends {enabled, message} only: it CLEARS the exemptions (fail closed).
- Timer daylex-maintenance-end fires Mon 08:30 UTC: it PUTs {"enabled": false} (clears the list) and disables itself.
- Timer daylex-vm-stop fires Mon 08:25 UTC and stops daylex-vm-win and daylex-vm-linux.
- Afterwards: `daylex-maintenance status` should say off and both VM units be inactive; remove those unit files and
  /usr/local/sbin/daylex-vm-stop.
- Not yet seen: a run from the CTO's app after the switch (check `requests` in /var/lib/private/daylex/
  operations.sqlite, read-only, if the user reports a problem).

JUST RELEASED — what to watch
- First Windows start after the update takes about 27 s (Defender's cloud lookup of the unsigned new executables,
  under the splash); later starts ~1 s. Authenticode signing removes it.
- The Mac WebKit login move (rfc/054) is unverified on a real Mac; CI unit tests cover the moves.
- macOS CI once failed `hdiutil verify` with EAGAIN on the fresh DMG (passed on rerun). If it recurs, retry the verify
  in app/build_macos.sh rather than rerunning by hand.
- Remove the paper_agent launcher and renamed_data.dart once the status heartbeat shows no build ≤ 2901.

WORKTREES
- <scratchpad>\client: branch daylex-20261121 (merged; the remote branch still exists on daylex-client).
  app/test_shots/ is untracked VM-only scratch: never commit it.
- <scratchpad>\server: branch maintenance-exempt-20261122 of the root repo, at ab39302 (daylex-server-20261121 at
  921d887 is its parent).
- Host: /tmp/daylex-style-eval holds the style eval trees and logs (no secrets), gone at reboot.

LLAMA TOOL GRAMMAR (rfc/055 addendum, lessons 21-11)
- llama-server's grammar allows a schema's declared properties only in declared order. An object a lawyer fills in
  free order declares no `properties`: fields named in the description (`_fields_text`), the app refuses unknown ones.
- To probe: change only the schema, ask the same thing, run at production sampling (kit/llm.SAMPLING) with no thinking.

TEST VMs (GPU host 45.155.175.129, ssh alias trainer; production shares it)
- daylex-vm-win and daylex-vm-linux run until Monday 08:25 UTC. Reach them with `ssh trainer 'ssh vm-win|vm-linux …'`.
  The input helper is ~/vms/qmp.py <sock> click|shot|keys|type.
- Windows VM: ~/vms/win/app.sh install|start|stop|kill|log|shot|click|keys|type; click the title bar (700,55) before
  sending keys. Linux VM (GNOME on Wayland): stop the app by PID; ~/daylex-linux-0.1.0-b2901.zip and
  ~/install-linux2901.sh re-test the update; the rfc/052 harness is ~/build.sh, ~/app.sh and ~/client.
- A Windows build from the scratchpad path needs `subst X: <scratchpad>\client` (MAX_PATH).

USER'S PC: the installed Daylex is 0.1.0+1301 and cannot self-update. Reinstall it from the v0.1.0-b3201 setup.

KNOWN, NOT DONE
- Browser audit notes from rfc/052, awaiting the user's choice: popups at (0,0); the toast covers the download bar;
  a page can be attached twice; WebView2's native dialogs are light; going back reloads; two sidebar items can be
  highlighted at once; session cookies lost on restart; tab labels shrink from 5 tabs on.
- rfc/051 follow-ups: readers in a child process with RLIMIT_AS; p7m/tsd signatures not verified, no PAdES; no emoji
  or CJK glyphs.
- rfc/055 follow-ups: a style panel in the editor; paragraph numbering; footnotes.
- Recurring eval misses: diffida_iban forgets the IBAN; parere_caparra sometimes stops early; crea_diffida «recipient
  is Edilnord»; scadenze_excel «exported as xlsx only».
- Audit from 20-11: MEDIUM delete is not erasure, no disk quota, the legacy ~/.daylex/server.json redirects in release
  builds, data at rest is not 0700; LOW session_id logged unescaped, the updater uses robocopy /MIR, one release key
  with no expiry.
- The grammar engine exits 143 on stop: add SuccessExitStatus=143 to its unit.
- The admin console has no field for exemptions (CLI only).

AWAITING THE USER'S OK
- rfc/050 F1, the admin key-rotation fix (…\0a0125f9-…\scratchpad\repo, uncommitted), the browser audit notes.

RULES
- Sinapsi: never open .sinapsi/ by path; use read_doc/write_doc, and new_doc for RFCs and ADRs; ADRs are superseded,
  never edited; end_task last.
- Push, releases, production rollouts, LLM or prompt changes (tool descriptions and schemas included), external data
  flows and TLS or security/access boundaries need the user's explicit OK (the auto-mode classifier enforces it).
  A merge to client main publishes the app (desktop and PWA).
- GUI tests NEVER on the user's PC: only in the VMs or CI.
- Stop processes by PID or unit, never `pkill -f` (`-x` is fine). Detach with `setsid nohup … </dev/null &`, and pass
  </dev/null to the local ssh.
- Flutter is pinned at C:\Users\Patrick\AppData\Local\Daylex\toolchains\flutter-3.47.9\bin. No dart format on edited
  files; keep each file's width. After touching a file behind a conditional export, run
  `flutter build web --release --no-pub` locally: analyze and tests see only the dart:io branch.
- Files are LF, except runs.py and runstate.py (CRLF). Windows python prints CRLF: `tr -d '\r'` before comparing.
- Prove each test fails without its fix. Restore a mutated file from its cp backup, never from git.
- A FastAPI route parameter that is not a dependency is a query parameter: never give a public route a `holder`.
- Rollouts: bundle from `git archive <commit> daylex_server`; preflight `diff -rq --strip-trailing-cr -x __pycache__
  -x admin_dist` live vs the base commit's archive, then rollout-api.sh; compare /health `source`.
- Root syncs: `git merge --no-ff -X subtree=src/client daylex-client/main` and
  `git merge --no-ff -X subtree=src/server <server branch>`; then `git diff --stat <branch> HEAD:src/<area>` must be
  empty and `python check.py` exit 0.
- Reply to the user in Italian.
