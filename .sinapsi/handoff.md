# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

LIVE:
- Production API 35e14f3604b3 since 21-11 03:13:35 UTC (server commit fafc97d, rfc/051). LLM Qwen3.8-27B UD-IQ3_XXS b1-7fe450e, unchanged.
- App v0.1.0-b2501 since 21-11 03:48 UTC (daylex-client main a0e66f8). The windows, macos and linux manifests at https://api.daylex.it/updates/<platform>.json serve build 2501.
- Admin console eec8a35.
- Rollback for the API: /opt/paperagent/api-backups/paperagent_server.20261121T031335Z (the previous ed3ca33f5bbd).
- Standing staging `paperagent-eval` (/opt/paperagent/api-eval, port 8797) still runs the OLD ed3ca33f5bbd, up since 19-11. Restage it at 35e14f3604b3 before the next eval baseline.

PRODUCTION IS IN MAINTENANCE until Monday 23-11-2026 09:30 Europe/Rome (user's request, 21-11).
- Set with PUT /v1/admin/maintenance (OperationsStore control row 'maintenance'). Public view: https://api.daylex.it/v1/client/status (maintenance true).
- Runs, document reviews and uploads answer 503; the app shows the message; local work stays available.
- Automatic end: /etc/systemd/system/daylex-maintenance-end.{service,timer} on the GPU host (sources in <scratchpad>\maintenance-end\).
  - The timer is armed for Mon 2026-11-23 08:30 UTC, Persistent=true.
  - The service PUTs {"enabled": false} through the admin Host, then disables the timer; Restart=on-failure every 60 s for up to 2 h.
- After Monday:
  - `deploy/maintenance.sh status` must say off;
  - remove the two unit files;
  - check the first real runs on 35e14f3604b3: exports, a large upload, an old-format file.
- To end it earlier: `deploy/maintenance.sh off`, then disable the timer.

Scratchpad = C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\1c816170-7901-4afe-b0ec-5b331b6cc7e4\scratchpad

REPOS:
- Root C:\Users\Patrick\Downloads\Daylex, master (no remote of its own; remote daylex-client is the client):
  - b36058d: src/server = fafc97d;
  - a92d913: src/client = client main a0e66f8 (subtree merge, history kept);
  - 9b07877: .gitignore without the whatsapp_bridge line.
  - `python check.py` passes: ruff, 1262 passed / 22 skipped, gen_dart --check, tripwire 0.
- Server worktree <scratchpad>\server, branch security-server-20261120 = fafc97d. It has no remote; root src/server carries it.
- Client worktree <scratchpad>\client, branch security-client-20261120 at 05f53a7, squash-merged as main a0e66f8 (PR #2, merged).
- runs.py and runstate.py are CRLF in HEAD: keep their endings. Everything else is LF; check with <scratchpad>\eol.py <repo>.

WHAT rfc/051 SHIPPED (rfc/051 Consequences has the details and the numbers):
- Server:
  - reads doc/xls/ppt via LibreOffice 26.2.6 nogui on the host, plus olefile and pillow-heif; also docx/xlsx/pptx, odt/ods/odp, rtf, eml/msg (attachments as sections), p7m/tsd/m7m, zip, heic, html, xml (FatturaPA), csv;
  - formats.ATTACHABLE is the single list, and gen_dart writes it into the app;
  - chunked uploads of 8 MiB up to 2 GiB per file (kit/limits.py), fascicolo up to 50,000 pages, a global BodyBudget, never per lawyer;
  - export_file(format) for docx/odt/rtf/txt/md/html/xlsx/ods/csv, gated on the run's declared exportFormats; installed apps keep export_pdf;
  - fixes found by the evals: legal Latin and lowercase titles no longer block exports (document_review._LEGAL_LATIN/_ABBREVIATIONS); a repeated identical export is refused until a MUTATING tool succeeds (gates._exported_unchanged); WhatsApp/PEC/SMS sending stops at intake (capability._MISSING_OPERATIONS).
- App:
  - every PDF is PDF/A-1b (veraPDF 1b 129/129 rules);
  - writers for the 9 formats in features/document/export/;
  - chunked upload with resume;
  - WhatsApp removed, and the old local folder is deleted at startup;
  - ExportCard touches only the app's own files.
- Evals on staging, on the exact released code: 48/52, 398/420. Shared scenarios: 44/48, 372/394, against the production baseline's 43/48, 373/394. One eval swings ±2 scenarios. Reports are in /tmp/daylex-formats-eval/p1/evals/out/ on the GPU host (20261121-033806 is the release run, 20261121-000538 the baseline).

KNOWN, NOT DONE:
- The gen_dart.py HEADER still says paper_agent_server/… in the 5 generated Dart files; check.py lists it as KNOWN. Fix it in src/server/scripts/gen_dart.py and regenerate in the NEXT client release, not alone: every push to client main publishes.
- rfc/051 follow-ups:
  - R0b: each reader in a child process with RLIMIT_AS, and PDFium out of the server process;
  - the evidence_card unit is guessed from the name;
  - p7m/tsd signatures are not verified, and written PDFs get no PAdES;
  - the renderer has no landscape page; emoji and CJK have no glyph in Inter;
  - "opens in Word without repair" is a manual check at each release;
  - the court rules come from secondary sources: compare them with the official texts.
- Pre-existing eval failures:
  - diffida_iban forgets the IBAN, on the baseline too;
  - parere_caparra sometimes stops without a document under provenance refusals.

REMAINING AUDIT ITEMS (20-11):
- MEDIUM:
  - delete is not erasure;
  - no disk quota (the upload disk reserve covers uploads only);
  - ~/.paperagent/server.json redirects url and key in release builds;
  - data at rest is plaintext without 0700.
- LOW:
  - public https://api.daylex.it/health and /v1/health answer 404 today (Caddy does not route them), so that item may be moot; confirm;
  - session_id is logged unescaped;
  - web_search does not filter names;
  - the updater uses robocopy /MIR;
  - one Ed25519 release key with no expiry.

AWAITING THE USER'S OK:
- rfc/050 F1 (Claude orchestrates, a local 9B reads the documents). It is over its token target: compress it on its next edit.
- The admin key-rotation fix in …\0a0125f9-…\scratchpad\repo\paper_agent_server, main eec8a35, uncommitted. On OK: commit, push and publish, then verify the symlink, the sha256 and /admin 200.

RULES:
- Never open .sinapsi/ by path: use read_doc/write_doc. new_doc for RFCs and ADRs.
- Push, releases, LLM or prompt changes and external data flows need the user's OK; the 21-11 OK covered only the three steps above. Only the admin explainer may be published autonomously.
- A tool-description or system-prompt edit is a prompt change: evals before the server release. Stage the eval from `git archive` of the commit you will release, and compare /health `source` with the bundle's.
- Bench on staging only; check activeRuns=0 on production.
- Stop processes by PID or by unit, never by pgrep -f. Inside `ssh 'a; b'`, `pgrep -f X` matches its own bash.
- Detach long remote jobs with `setsid nohup … </dev/null &` and pass `</dev/null` to the local ssh.
- A script run outside /opt/paperagent/api needs PYTHONPATH: the venv's site-packages holds an old paperagent_server.
- Flutter is pinned at 3.47.9 in C:\Users\Patrick\AppData\Local\Daylex\toolchains\flutter-3.47.9\bin, never C:\src\flutter. No dart format on edited files.
- release-notes.md in the client is rewritten at EVERY release: lawyer-facing Italian, 1-12 lines, at most 220 characters each, validated by scripts/release_notes.py.

NEXT:
1. After Monday 09:30: confirm the maintenance is off, remove the timer units, and watch the first real runs on 35e14f3604b3.
2. Restage paperagent-eval (port 8797) at 35e14f3604b3 as the new baseline.
3. Wait for the user's OK on rfc/050 F1 and the admin key fix.
4. Next client release: carry the gen_dart header fix.
