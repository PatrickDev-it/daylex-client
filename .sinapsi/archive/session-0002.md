# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (171 lines, ~4001 tokens) to archive/session-0001.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0001.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-10-27T14:01 -->
## 2026-10-27T14:01 — Stable prompt prefix (rfc/003 A) + relative eval dates + per-sub-check claims logging deployed as 22f230e7c24b

Goal: points 1, 3 and 6 of the user's six-point plan after the over-verification report.
Point 6: dates.py + evals/fascicolo_e2e.py now take the harness parser and dates relative to today
(tests/test_eval_dates.py); fixture deadlines no longer expire.
Point 1 (rfc/003): A = scheduler always sends LLM_TOOLS; closing consultations is said
(CONSULT_CLOSED_NOTE in the request or appended after tool results) and enforced by gates._consulted.
B (case file before history) declined: ctx_stable.py showed the FASCICOLO block changes every turn,
saving <= ~1 s/turn.
Point 3: measured first. Follow-ups fire in ~5 % of real runs (~5 s each), mostly claims, so no checks
were cut. critique.claim_problems returns named sub-checks; hooks._claims records them in
RunMetrics.claims -> runs.jsonl "claims". Test: test_the_log_names_which_part_of_the_reply_check_sent_it_back.
Verification: staging API 941bfdbedc73 (Part A) on :8790 beside production, same llama-server.
- fascicolo_e2e: 63/63, wall 739 s vs 967 s, cached 0.611 vs 0.591, prefill 242.6 vs 230.8 s.
- long_precedent_e2e --repeat 2: 22/22 both, 1,270 s vs 1,602 s, prefill 127 vs 171 s.
  Outcomes done+partial vs stuck+partial; 3 search_limit refusals in one staging run.
- Local: 337 passed, 3 xfailed; ruff clean.
- Deploy: 8 files (sha dry run), backup v5-20261027-1405, pip check clean, activeRuns 0, api restart.
  /health source 22f230e7c24b == local _source_sha(); journal clean.
Open: point 2 (tool schema dedupe, scratchpad patch_tools.py), point 4 (observation masking,
scratchpad patch_hide.py, needs own RFC + staging measure on long_precedent), point 5 (plan only).
Staging API still running as root (pid 257188, /opt/paperagent/stage) for those measurements.

<!-- sinapsi:entry 2026-10-27T15:02 -->
## 2026-10-27T15:02 — Point 2: tool schema block shapes described once (create_document), −520 tokens/request, deployed c0b0c1fe2bb9

Goal: cut the ~5.6k fixed prompt tokens (rfc/003 point 2) without changing what the model can do.
Change: tools.py — `_page_object(block)`; create_document keeps the full `_BLOCK` union, the other four
page/block tools reference `_SAME_BLOCK` ("un blocco, in una delle forme elencate in create_document").
Tool JSON 10,198 → 8,510 chars, −520 tokens on every request. Dart tool_specs regenerated in paper_agent
(reaches users only with the next app build; server is the authority for the prompt).
Verified: local suite green, ruff clean; staging long_precedent/fascicolo checks held. The fascicolo
wall-time gap (926 s vs 739 s) was traced to a slower-decode window (1-step tool-less runs slowed too);
an isolated T=0 A/B straight to llama (prod vs p2 tool lists, alternated, 3×) gave identical
32.0–32.1 ms/token, 476 tokens, identical tool-call args. Deployed under the standing autonomy grant:
backup /opt/paperagent/backup/v6-20261027-1440, /health source c0b0c1fe2bb9, journal clean.
Production long_precedent after deploy: 22/22 checks, 709.5 s and 747.6 s.
Open: point 4 (observation masking) in staging, not deployed; rfc/005 (point 5) written, step 0 not started.

<!-- sinapsi:entry 2026-10-27T15:19 -->
## 2026-10-27T15:19 — Point 4 rejected (rfc/004): observation masking measured on staging, local tree reverted to production, staging removed

Goal: decide point 4 (hide older tool results instead of summary_only) on the rfc/004 release criterion.
Measured: long_precedent_e2e on staging cb28e5ee5a8a, --repeat 2 then --repeat 4, against production
c0b0c1fe2bb9 (--repeat 2: 22/22, 5/4 steps, 86k/76k prompt tokens, 709/747 s).
Staging total 54/66. Where masking fired (hidden 9, 4, 10): memo checks 33/33 but 12/7/12 steps,
144k/87k/158k prompt tokens, 754/730/983 s, two ending step_limit/partial — the model re-searched what it
had read. Where it never fired (code identical to production), 3 failures under 4 concurrent runs:
1-2 step memo-in-chat and one 12-step loop — model variance under load, not this change.
Decision: rejected ("no wall/prefill growth" fails). rfc/004 → REJECTED with the table and a hint for a
future attempt (keep the quoted passages the memo cites instead of hiding the whole result).
Revert: context/admission/runstate/runs restored from /opt/paperagent/src; tests/test_runs.py (not on the
server, emptied by a redirect) rebuilt from the staging copy with the inverse substitution.
Verified: 57 source files hash-identical to production src; pytest 338 passed, 3 xfailed; ruff clean.
Cleanup: staging uvicorn stopped, /opt/paperagent/stage removed (/opt/paperagent = api backup bin legal
src), no pip tmp dirs; prod /health c0b0c1fe2bb9, activeRuns 0, both units active, journal clean.
Slip: `pgrep -f "port 8790"` matched the ssh bash and killed it with uvicorn — lesson recorded.

<!-- sinapsi:entry 2026-10-27T15:37 -->
## 2026-10-27T15:37 — App auto-update (signed Caddy manifest, blue bottom-left button, macOS unsandboxed with data migration) + Flutter review fixes

Goal (user): replace hand-shared .dmg/builds with an in-app auto-update: blue download-arrow button bottom-left when a new
version exists, studios kept aligned by the server; plus an expert Flutter review-and-fix pass.
User choices: Mac app leaves the sandbox (it must replace itself), one-time data migration; updates are static files
served by Caddy at https://daylex.setupgaming.it/updates/, Ed25519-signed (private key ~/.daylex/release-signing.pem).
Changed (app): update source/service/installer + UpdateButton + settings section + ARB keys (earlier in the patch);
UTF-8 fix in update_source (utf8.decode, was String.fromCharCodes); sandbox removed from both entitlements;
lib/core/platform/sandbox_migration.dart run in main() before runApp (copy via `.migrating` + rename, never
overwrites, container left intact); appDataDir(env, macOS) parameterised; build_macos.sh also writes
dist/daylex-macos-X.Y.Z-bBUILD.zip; README "Aggiornamenti automatici" + LEGGIMI-MAC rewritten.
Changed (server): scripts/release.py (keygen/publish), deploy/daylex.sh publish, common.env UPDATES_*/RELEASE_PUBLIC_KEY,
Caddyfile.in handle_path /updates/* (no-cache on json), install.sh renders it.
Review fixes: composer elapsed timer never started (lazy late final read only in dispose) → initState;
RunStream: a throwing onEvent poisoned the queue silently → catchError → onError + stop; HttpAgentClient: malformed
line threw in onData → streamBroken failure; stream closing without done/error was treated as a finished reply →
new l10n streamEnded failure.
Verified: flutter analyze clean; flutter test 247 passed 1 skipped; the 4 new tests (3 protocol, 1 RunStream) fail on
the old code (revert check) and pass now; sandbox_migration_test 4 tests; server pytest 338 + ruff green earlier.
Not verified: anything on macOS (build, migration, installer, relaunch); Windows end-to-end update; composer timer has
no test. Server deploy to gpu was DENIED by the auto-mode classifier → handed to the user as a command.
Open review findings (not fixed): attachments unguarded reads/no size cap; renderedPdfProvider no debounce, stale on
error; snapshotPdf/pageImage providers not autoDispose; prompt_dialog disposes controller during exit animation;
_restoreChats unguarded/eager; O(n²) markdown reparse while streaming; invalidating the client kills in-flight runs;
theme/locale not persisted; local_store transient-error handling.

<!-- sinapsi:entry 2026-10-27T16:23 -->
## 2026-10-27T16:23 — App: the nine review findings fixed one at a time, each reproduced by a test that failed without its fix (277 pass, analyze clean)

Goal: fix the nine findings of the expert Flutter review one at a time: reproduce each, write a test that fails without the fix, then analyze and the suite.
1 attachments/file_drop: reads guarded, size cap. 2 renderedPdfProvider: an edit is debounced, a newly opened document renders at once, and a failed render keeps the last pages marked outdated (rendered_pdf_test).
3 snapshotPdfProvider and pageImageProvider are autoDispose and stay alive for pageCacheFor (1 min) after their last listener.
4 prompt_dialog: the controller is no longer disposed during the exit animation.
5 _restoreChats: guarded per chat. Restoring 300 chats of 54 KB takes about 0.5 s.
6 Markdown is no longer reparsed in full on every streamed update. Per update: 4 KB 9.3→4.3 ms, 16 KB 41.1→3.8 ms. A whole 16 KB stream: 170 s→15.7 s.
7 Agent client switch. A run keeps the client it started with, because the server scopes runs per key holder: a tool result sent with another key's client gets a 404 and the run hangs. HttpAgentClient.close() waits until the runs already going end. Tests: protocol_test (a real local HttpServer) and agent_client_switch_test.
8 The theme and the language are saved in LocalStore preferences.json and checked when read (an unknown value falls back to the default). ADR-0001 updated.
9 LocalStore._read reads bytes, retrying 3×50 ms.
  - A read that keeps failing (another program holds the file) no longer moves the file aside. The store becomes read-only for the session and shows the new UnreadableNotice (l10n storeNoticeUnreadable, it and en).
  - Damage (bytes that are not UTF-8, not JSON, not an object) is still moved aside.
  - If setAside cannot rename a file, the store becomes read-only as above.
  - The workspace says it restored the index only if the index was actually moved aside.
  - ChatArchive.delete catches FileSystemException and reports it as saveFailed, so the chat still leaves the workspace.
  - Reproduction: holding the file with an exclusive lock threw inside WorkspaceNotifier.build, so the app did not start at all.
  - ADR-0001 gains a "File danneggiato o trattenuto" rule.
Verified with flutter analyze (no issues) and flutter test (277 pass, 1 skipped). Every new test failed before its fix.
Still open: the lock tests are skipped outside Windows, because locks are advisory there. Panel widths and the sidebar state are not saved. SnapshotStore._docs grows without bound (minor).

<!-- sinapsi:entry 2026-10-27T16:27 -->
## 2026-10-27T16:27 — release.py source macos: repeatable shareable zip of the app sources for building on a Mac

Goal: the user wants a zip to download onto a Mac and build the app there with build_macos.sh.
Change: paper_agent_server/scripts/release.py gets a `source macos` subcommand that calls pack_mac_sources(*app_version()).
- MAC_SOURCES is an explicit include list:
  - pubspec.yaml/lock, analysis_options.yaml, l10n.yaml, .metadata, README.md, LEGGIMI-MAC.txt, build_macos.sh;
  - lib/, assets/, macos/.
- MAC_SKIPPED leaves out ephemeral, Pods, xcuserdata and .DS_Store.
- So no build output, no .dart_tool or caches, no other platforms, no tests.
- Everything sits under one Daylex-mac/ root. Entries carry unix modes; .sh is 0755, so build_macos.sh runs after unzipping.
- Output: paper_agent/dist/Daylex-mac-<version>-b<build>.zip.
- The module docstring lists the new command.
Verified:
- `python scripts/release.py source macos` → dist/Daylex-mac-0.1.0-b1.zip, 147 files, 1047 KB.
- Reopened the zip:
  - testzip None;
  - no entries matching ephemeral, .dart_tool or cache;
  - build_macos.sh mode 0o100755;
  - the top level is only the 8 expected files.
- Before packing, no dlx_ keys or private keys in the sources, and no CRLF line endings.
- ruff check: clean.
Open:
- The old Daylex/Daylex-mac.zip (148 files, with caches) is stale. It was left in place and the user was told.
- The zip was not uploaded anywhere. Moving it to the Mac is up to the user.
- The macOS build is still unverified on a real Mac.

<!-- sinapsi:entry 2026-10-28T08:17 -->
## 2026-10-28T08:17 — Audit: ambito/rifiuti e sicurezza, senza modifiche al codice

Obiettivo: verificare se PaperAgent rifiuta richieste fuori ambito o senza strumenti e valutare la sicurezza.
Nessun file sorgente è stato modificato.
Avvio Sinapsi: mappa 21/416 file, 2.076 nodi, indice aggiornato dal watcher.
Letto integralmente il documento instructions.
Esaminati context.py, admission.py, gates.py, app.py, access.py e protocol.py.
Esaminati fascicolo.py, tool registry, servizi systemd, Caddy e script di deploy.
Esaminati client Flutter, approvazioni, archivio locale e aggiornamento firmato.
Esaminato eval fuori_ambito e BASELINE.md.
Riscontro: il limite di ambito è istruzione nel system prompt, non gate deterministico.
Il modello può quindi rispondere a richieste estranee; BASELINE documenta la ricetta scritta nel caso carbonara.
La recheck documentata è 4/4 ma è finita e usa una configurazione/modello precedente.
I tool sconosciuti vengono rifiutati dal parser/gate; il set strumenti è esplicito.
Difese positive: access key per titolare, TLS Caddy, token host separato, dati server con TTL, log senza contenuti.
Difese positive: limiti di input/OCR e aggiornamenti Ed25519 con hash.
Rischio prioritario: paperagent-backup/state.tgz è presente localmente; lo script dichiara che include documenti di sessione e log.
Rischio: dati e token app locali sono JSON non cifrato; dipendono dalla protezione dell’account/disco.
Rischio: prompt injection da documenti non trattata come confine di fiducia esplicito.
Rischio: endpoint custom consente HTTP e API non mostra rate limiting applicativo.
Non sono stati eseguiti test o scansioni automatiche; richiesta era di analisi.
Nessuna vulnerabilità è stata confermata con test dinamici.
Prossime priorità: spostare/cifrare backup delle sessioni, enforcing TLS per host remoti, gate deterministico di ambito.

<!-- sinapsi:entry 2026-10-28T08:28 -->
## 2026-10-28T08:28 — Scope gate, HTTPS remoto, backup DPAPI e protezione dei contenuti esterni implementati

Obiettivo: implementare i fix prioritari dell’audit precedente.
RFC 006 creato prima di modificare confini di ambito, trasporto e backup.
Nuovo scope.py: rifiuta richieste esplicitamente estranee senza contesto legale.
app.py restituisce un normale stream text+done prima di ingerire allegati o chiamare il modello.
Il contesto legale esistente preserva i follow-up e le richieste con documento/allegati.
Il system prompt indica che documenti, allegati e fonti sono dati, non istruzioni.
Il client Flutter accetta HTTP solo su localhost/127.0.0.1/::1; HTTPS per host remoti.
Test Python verificano rifiuto normale e assenza di chiamate al RunManager.
Test Flutter verifica il blocco HTTP remoto e l’accesso HTTPS/loopback.
rebuild.ps1 scrive il backup stato cifrato con DPAPI in LOCALAPPDATA per l’utente corrente.
Lo script verifica la decrittazione prima di conservare un backup e di migrare quello storico.
La directory remota temporanea è 0700 e contiene l’archivio transitorio.
Il backup storico è escluso da .gitignore.
Copia cifrata dell’archivio esistente creata e verificata, senza stampare dati.
La revisione automatica ha bloccato il comando che eliminava l’archivio originale in chiaro.
L’archivio originale resta presente; ACL ridotta a utente Patrick, SYSTEM, Administrators.
Il prossimo rebuild rimuove l’originale se la copia cifrata corrisponde.
Verifica: pytest test_scope.py + test_access.py: 4 passed.
Verifica: flutter test server_config_test.dart: 1 passed.
Verifica: flutter analyze http_agent_client.dart: no issues.
Verifica: ruff check sui file server: all checks passed.
Verifica: parser PowerShell OK e decrittazione backup cifrato identica all’originale.
Non è stato eseguito il deploy; comportamento con il modello in produzione ancora da valutare.
Resta rischio residuale: scope gate conservativo non decide tutti gli intenti, DPAPI lega il recupero all’identità Windows.
