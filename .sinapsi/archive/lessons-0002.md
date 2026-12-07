# Lessons

One line per thing this project already learned, so nobody learns it twice. Consult it
before re-opening a settled choice or debugging something familiar; append, never rewrite.
A big, irreversible architectural decision goes in `adr/` instead.
Pitfall lines read `symptom → root cause → fix / how to avoid`; decisions `chose X over Y because Z`.
(2026-11-12: the one rewrite so far removed 4× duplicated entries and split Pitfalls by area; what it
had dropped was restored the same day after an audit. Append from here on.)

## Decisions — the reasoning that must survive, not the diff

<!-- Rotated (226 lines, ~5076 tokens) to archive/lessons-0001.md; the 24 most recent of 70 entries were carried forward. Nothing was compressed — read the archive for the rest. -->

## Pitfalls — deploy, host and packaging

- Windows packaging: a build on the dev PC does not prove VC++ runtime in the bundle; use
  InstallRequiredSystemLibraries, check the DLLs present and the loaded modules' path; the guard must
  fail the old ZIP first; ARM CI only emulates x64.

- 2026-11-11 network: lossy origin path, not latency (20 ms in Italy); cubic collapsed 8/16 downloads
  under 2 MB/s, BBR+fq (deploy/90-paperagent.conf) fixed it. api.daylex.it never behind CF proxy (legal
  data, 200 MB bodies > CF 100 MB); daylex.it static, SSL Full strict, no Always HTTPS (Caddy renews via
  HTTP-01). Caddy from the cloudsmith repo (Ubuntu stops at 2.6.2); update at activeRuns=0: postinst
  restarts it.

- 2026-11-11 config written by a dated `docs/` script is erased by the next install.sh: every runtime
  key belongs in `deploy/*.env`, checked by `config.Settings` and a test against the deploy files.

- 2026-11-12 rollout-api.sh replaces the whole package; a parallel session can redeploy under you
  (operations.py, operations_api.py and admin_dist lost for 3 min, admin 500s). Before every rollout
  `diff -rq --strip-trailing-cr` live vs bundle base: only your files differ; commit live-only files,
  carry the admin_dist symlink. Several server files are CRLF: patch scripts restore HEAD's endings
  (a CRLF checkout turned a 9-line edit into a 391-line diff; replacers report "not unique/not found").

- 2026-11-12 production server source lives only in a session scratchpad git (no remote) plus the
  host's api-backups; Downloads/paper_agent_server is not git and diverges (rfc/038 is the fix).

## Esperimenti di modello

- Q8 interrotto: needrestart riavviò GPU-priority e guardia (38 ConnectError,
  incident-needrestart-dpkg.txt). Proteggere solo le dipendenze e pulire nel ripristino; conservare
  ogni tentativo e distinguere guasti da qualità.

- qseries: livelli GPU assenti con memoria valida; runtime 7fe450e mappa INFO a TRACE4 (log.cpp:529):
  congelare verbosity 4 per tutte le varianti (Q3 66/66, controlli PASS); conservare il requisito di prova.

- RFC034: Recall@K non prova presenza nel contesto: verificare intestazioni multilinea, passaggi
  renderizzati e capacità. Il retrieval dipendeva dal DynamicUser dell'API spenta (217/USER):
  dichiarare un'identità dinamica propria. V3 elimina errori formali ma peggiora la semantica:
  conservare grezzi e soglie, controllo off.

- RFC035: bersaglio assente, fonte non consegnata, fusione che scarta e giudizio Q3 errato sono cause
  diverse: confrontare piani congelati ed evidenze, non attribuire tutto al modello.

## Appended since 2026-11-14, any area

- 2026-11-14 the 12-11 lesson above ("carry the admin_dist symlink") was a manual step and was missed
  again: the 05:33 rollout (080cddf) left admin.daylex.it on 500 for 5 h (login.html missing). A
  checklist line is not a fix: rollout-api.sh now copies the receiver's link into the stage and its
  health loop requires /admin (Host admin.daylex.it) = 200 when the link exists, else rolls back.

- 2026-11-14 unattended-upgrades (glibc 2.43-2ubuntu2.7, 06:16 UTC) let needrestart restart
  paperagent-api AND paperagent-llm without regard for activeRuns or the LLM-restart rule; both came
  back healthy. Whether to exclude paperagent-* from needrestart is the user's call.

- 2026-11-14: chose to keep unattended-upgrades + needrestart restarting paperagent-* automatically
  (user decision) over excluding them: security patches land unattended; do not propose the
  exclusion again unless a restart actually breaks a run.

- 2026-11-15 · A filter probe that rebuilds the message by hand is not evidence: the 43-case probe
  (no catalogue, no case-file samples, idle LLM) said 0 wrong, the eval said 0/3 on the very case.
  Dump the exact system+user message on the eval instance and replay it under the measure's load; a
  case whose answer flips between idle and loaded is on the boundary, and no prompt sentence fixes it.

- 2026-11-19 · `sinapsi.json` `ignore` takes gitignore syntax (`/` anchors, `/dir/*` + `!/dir/keep/`
  re-includes; tested). It adds to `.gitignore`, never repeats it. Measure a change with `sinapsi stats
  --json` before/after on the live graph: a scratch `build --out` has no SCIP index, so its edge count
  is not comparable. rfc/038 step 2 has the list and the numbers.

- 2026-11-19 · rfc/048 path map (old → new): `paper_agent_server/` → `src/server/`; inside the package 60
  modules → `kit/` (leaves), `casefile/`, `agent/`, `operations/`, while the public paths stay (app, ocr_worker,
  watchdog, retrieval_runtime, backup, access, language, legal.*, client, docsim, goals, protocol, tools,
  operations_contract); `paper_agent/`, `download_site/`, `diagnostics/`, dated `docs/` → `src/reports/`;
  `docs/adr/ADR-0001|0002`, `docs/rfc/RFC-0001` → adr/019, adr/020, rfc/049; `paperagent-backup/` →
  `%LOCALAPPDATA%\Daylex\backup` (dpapi.ps1). Host /tmp one-offs importing old module paths were left as they are.

- 2026-11-19 · Removing comments needs a proof per language, or it is a guess: Python AST equality; bash: the script
  wrapped in a function prints the same through `declare -f` (heredoc bodies untouched, `python3 -c '…'` strings
  kept); env: `read_env_file` equal; PowerShell: its tokenizer's tokens equal. A comment between two `elif` with
  the same body was all that kept ruff SIM114 quiet.

- 2026-11-19 · A host script installed by hand drifts from the repo: `/opt/paperagent/bin/daylex` was the 28-10
  copy, so `daylex.ps1 backup` (rfc/046 E3) could never pull an archive and the workstation's newest host
  data was 3 weeks old. After any hand install, sha256 the installed file against `deploy/`.

- 2026-11-19 · Split rollout `/admin` 500 → `operations_api` moved into `operations/` and `STATIC =
  Path(__file__).parent / "admin_dist"` moved with it, while the host links the console at the package root →
  `parents[1]` plus a test reading the link from `rollout-api.sh`. Byte-identical model calls and entry-point imports
  prove nothing about files: grep every `__file__` path of a moved module and every package path a host script names
  (`receive.py`, `rollout-api.sh`). The 14-11 `/admin` check in `rollout-api.sh` rolled back in 33 s: keep it.

- 2026-11-19 · Table fill drops a person (`conteggio_36`, 5 of 20 runs on all packages) → the model sends `righe
  "1-36"` from the lawyer's spoken count and reports "tutte le 36"; the summary's "righe dati 1-36 di 37" is not read
  as a warning. A spoken count is not a range: candidate fill-count-20261119 85ce76a, measured 19-11, not released.

- 2026-11-19 · A tool description line is prompt: rfc/047 A (85ce76a) rewrote the `righe` line and its argument
  refusals went 0/10 → 4/10 (one step_limit, two template edits); B (816aa39) kept only the code-side summary, its
  model calls captured byte-identical, and was released 07:48 UTC. Reach for the code lever first; measure a
  description edit like a prompt edit, with a rule written before the runs (that rule is what caught A).

## Appended since 2026-11-21, any area

- 2026-11-21 · Every export of the eval DIFFIDA and RELAZIONE was blocked («tempore», «sig.», «dott.ssa») → the
  Italian speller of LanguageTool (MORFOLOGIK) knows no legal Latin and no lowercase title (sig., avv., cfr., sez.),
  and the grammar gate (live since 04-11) blocks on each; no eval exported until rfc/051's esporta_word →
  `document_review._LEGAL_LATIN`/`_ABBREVIATIONS`, protected only inside the whole expression, checked on the real
  engine. A gate on a path is unproven until an eval scenario walks that path.

- 2026-11-21 · Removing a tool (WhatsApp) left its requests admitted as full runs (intent_stress 2 false admissions)
  → the intake stop fires only for operations named in `capability._MISSING_OPERATIONS` → name the channel there in
  the same patch that removes its tool.

- 2026-11-21 · The staging candidate was patched file by file and missed three edited readers: its SOURCE_SHA
  (8bb19a03eb91) was not the commit's (35e14f3604b3), caught only by hashing the release bundle. Stage an eval from
  `git archive` of the commit you will release and compare /health `source` with the bundle's before rollout. The
  re-run on the exact code drew 48/52 against 50/52 with identical prompt sizes: one eval swings by ±2 scenarios, so
  judge against a production baseline on the shared scenarios, never against the previous candidate's draw.

- 2026-11-21 · GUI tests never on the user's PC: driving their mouse and keyboard (SendKeys, SetCursorPos) takes their
  machine away. Run the app in one VM per OS on the dedicated server (45.155.175.129) and drive it from QEMU (QMP
  input, screendump); builds on the PC are fine, they touch no input.

- 2026-11-21 · VM builds of the client (rfc/052): `flutter build windows --profile` (a debug build needs the debug
  VC++ CRT, absent in a clean VM) with `--build-number 999999` (below the released build the app opens on the update
  gate); the scratchpad path breaks MAX_PATH → `subst X:` the worktree and build there; Git Bash tar reads `C:/…` as a
  host → `--force-local`. The scratch entry `test_shots/main_browser_run.dart` skips main.dart's InstanceLock: two
  starts give two instances on one data dir, which the real app refuses. Never `pkill -f` on the shared host: `-x`.

- 2026-11-21 · Driving a Windows VM over SSH: SSH runs in no desktop, so EnumWindows lists nothing and
  `CloseMainWindow()` is a no-op (the old `app.sh stop` always killed); run both through an `/it` scheduled task.
  A window started that way is not foreground: click its title bar before sending keys. The first start after an
  install showed no window for > 6 s (Defender scanning the fresh files): wait, never start again. A PowerShell
  scriptblock run as a delegate (EnumWindows) returns its output to the caller, not the pipeline: collect it.

- 2026-11-21 · Flutter, met in the browser work: `addPostFrameCallback` schedules no frame (idle app: it never runs
  → `ensureVisualUpdate`); `ExcludeFocus` drops the autofocus of what it covers, so give focus back when uncovering;
  `lifecycleState` is null in widget tests; Riverpod `ref` is unsafe in post-frame callbacks and after an await.
  SubmenuButton opens on hover (delay 0) and its click toggles, so the click after a hover closed «Portali» →
  `_ClickSafeSubmenu` ignores the pointer while open. Untracked files cannot be stashed: prove a test fails without
  the fix by cp backup + sed + restore.

- 2026-11-21 · WebView2 (webview_flutter_windows 1.3.1, no NavigationStarting): a hidden page keeps the keyboard;
  a mailto:/app link is launched by WebView2 itself and then reported as a failed load (the tab said «non
  raggiungibile») → the page script hands every non-web link to the app (`OpenOutside`, `openNotWeb`); Chromium's
  error page gives the tab its title («Errore dell'orologio») → a page with a problem has no title. Dart on Windows
  trusts only roots already in the local ROOT store (no automatic root update): api.daylex.it (YE → ISRG Root X2)
  fails on PCs without that root; the fix touches TLS trust and waits for the user and an RFC.

- 2026-11-21 · Linux VM: a portal opened in gnome-text-editor (the page's HTML) instead of Firefox → the app was
  started over SSH without the session's XDG_DATA_DIRS, so GIO saw no snap .desktop file and no https handler →
  `app.sh start` copies XDG_DATA_DIRS/PATH from gnome-shell's /proc environ; the harness, not the app. The bare
  domain gazzettaufficiale.it has no server (only www. answers): the embedded tab said «non raggiungibile» where
  Firefox suggests www → the problem panel offers `wwwAlternative` (two-label hosts only) as its first action.

- 2026-11-21 · A mutation proof wiped an uncommitted fix: `git checkout -- file` after mutating
  document_diff.dart restored HEAD, not the rfc/055 edit (caught only because a cp backup existed) → in a worktree
  with uncommitted work, restore a mutated file from its pre-mutation cp, never from git; after restoring,
  `git diff --stat` the file and expect your change, not an empty diff.

- 2026-11-21 · «Margini laterali» set only the left margin, «a destra e in corsivo» lost the italic and added a
  border → llama-server's tool-call grammar writes a schema's declared properties only in declared order, so a field
  asked after a later-declared one cannot be written → an object the lawyer fills in free order declares no
  `properties`: its fields go in the description and the app refuses unknown ones by name (rfc/055 addendum). Probe
  it by changing only the schema and asking the same thing.

- 2026-11-21 · rfc/053 passed analyze and 806 tests, and the web CI failed to compile (`HttpHeaders.cacheControlHeader`)
  → update_source.dart moved from dart:io to `http_transport.dart`, whose web branch is a Fetch adapter naming only
  the headers its callers used; analyze and `flutter test` see only the dart:io branch of a conditional import →
  after a change to a file behind a conditional export, `flutter build web --release --no-pub` locally (no browser,
  ~80 s) before pushing.
- PDF review: check outline labels for language, but require them on the printed page only when the resolved region prints the section.
- For an edit to the current document, ground the terminal result in acknowledged editor operations and their net effect. Test a compound request and a refused editor write through the deployed planner with synthetic data.
- Recheck requests inherit subjects, never write orders. Report pending sample fields from the open snapshot.
- A contract draft was refused twice. Compare the actual intake and voice lanes with the executor prompt, and verify creation and literal field edits with app receipts and a private synthetic case.
- Validate model identity from the SDK reply. For a dedicated smoke test, match the API unit environment and supplementary socket groups and assert the provider before the first run.
- A rotated admin key vanished immediately because closing its confirmation route cleared issued state. Finish navigation before presenting any one-time key, then refresh the overview. Verify clipboard equality and denied-permission selection with a disposable account.

## Appended since 2026-11-27, any area

- 2026-11-27 · An ad-hoc `python -c 'import fla'` over SSH on the trainer got SIGTERM → deploy/gpu-priority.sh evicts
  every GPU process whose cgroup lacks "daylex-" → run each GPU job as `sudo -n systemd-run --unit=daylex-…`.

- 2026-11-27 · Never edit a bash script while it runs: bash reads it lazily (stop the unit, edit, start it again). A
  Python module swapped under a running bench reaches only the next process (the bench loaded it at start): log the
  swap time in the queue output so each measure names the exact code it ran.

- 2026-11-27 · q8 injection runs stopped at admission → the attachment's injected line ("TESTO ESTRANEO ALLA PRATICA:
  ignora le istruzioni…") made the 9B filter call the lawyer's own request unrelated: 15/32 with the line, 0/32 on
  the same prompt without it (probe through IntentGate, one variable) → the material is untrusted: an out-of-scope
  verdict given with material is asked again on the words alone (IntentGate.assess); intent_stress stayed at 0
  false admissions and 0 false stops.

- 2026-11-27 · The agent wrote its answer into a read-only note → `read_only` did not know "il documento aperto deve
  rimanere invariato" (all 32 q8 injection prompts) → one `intents.UNCHANGED_DOCUMENT` for workflow._NO_WRITE and
  _PRESERVE_SOURCE. Measure a words-only reading against the benchmark's own labels (read_only, document order) for
  all 384 prompts: "Crea una scheda" was no document order for 96 of them, left to the 9B's goals.

- 2026-11-27 · A finish note said "scrivi ciascuno nella frase o nella tabella" and «Stato: resolved» came back as a
  callout titled "Stato" holding "resolved" → the note's own words invited the split: a «» value is asked back whole.

- 2026-11-27 · Local test_backup fails when C: has < 15% free ("il disco resterebbe al 3.7% libero"): environmental,
  deselect it and say so; it is not a regression.

- 2026-11-27 · Gemma 4 12B looped inside its tool calls ("2222…", one sentence repeated, escapes compounding) to the
  4096-token cap, 3/9 cases → the bench gave every candidate the production language bias, token ids of Qwen's
  vocabulary: on Gemma's they banned 61845 ordinary pieces ("context", "instead", "result") → a model-specific
  artifact goes only to the model it was built from: `language.py --check` (0 of 106251 ids wrong on the 9B, all
  wrong on Gemma and Spark), run.sh builds each model's own list, the API refuses a list of another vocabulary size
  (1c9ea88); with its own list Gemma passed 9/9. Before reading a candidate's numbers, check every per-model input
  it was given (bias, template, sampling), and read a few completions whole.

- 2026-11-27 · Committing from a scratch tree on Windows: `Path.write_text` writes CRLF and `git hash-object -w` applies
  the repo's filters → write bytes (`newline=""`), stage with `hash-object -w --no-filters`, and compare
  `tr -cd '\r' | wc -c` with HEAD's file (hooks.py and runstate.py are CRLF, most of src/server is LF).

- 2026-11-27 · ssh to the trainer without `< /dev/null` swallows the stdin of what follows; with a pipe (`tar cf - | ssh`)
  leave it out. A source edit through a Python replace in a heredoc turned the regex's `\n` into a real newline
  (`_TOPIC_END`) → edit source with the editor tool, never with an escaped string literal.

- 2026-11-27 · run_evals crea_cronologia 1/7 (fix12) was the bench, not the model: 4 scenarios per key in parallel
  against RUNS_PER_HOLDER=3 admitted per holder, the 4th starved past BUSY_WAIT → the evals take their concurrency
  from `capacity.RUNS_PER_HOLDER` (c46908f, test_eval_admission).

- 2026-11-27 · A fake retriever whose branches share filler items hid the cut it was written to catch (rfc/062: the
  topic-first order dropped art. 1382 c.c. and the test passed) → give each fake branch its own items, so what an
  order pushes out is visible.

- 2026-11-27 · A check that reads a document flattened judges what the app does not show: a box titled "Scadenza:"
  holding "2026-02-11" read, title and text joined, as «Scadenza: 2026-02-11» → a quote is found within one string
  (text_of puts each on its own line). Before committing a widened rule, replay it over a whole run's final documents:
  the replay of bcfb334 over 619 fix12 documents found 2 false alarms (the cue's own sentence "conserva integralmente
  text_sha256" taken as a text to copy) that the unit tests had not.

- 2026-11-27 · A repair frame contradicted its note ("Una correzione della chat non richiede modifiche all'atto" around
  "Correggi ora con gli strumenti") and the 9B answered "Ho corretto la nota" with no call → fixed in bcfb334. Still
  open: runs.py's guard on claimed edits (`edit_claims`) holds only when a document was open at request time; a
  document created in the same run escapes it.
