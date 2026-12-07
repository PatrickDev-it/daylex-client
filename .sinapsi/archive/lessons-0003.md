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

<!-- Rotated (247 lines, ~5353 tokens) to archive/lessons-0002.md; the 25 most recent of 51 entries were carried forward. Nothing was compressed — read the archive for the rest. -->

## Appended since 2026-11-21, any area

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

- 2026-11-27 · deploy/install.sh carried a literal `\n` where a line continuation was meant → written through a Bash
  heredoc, `\\` collapses to `\`; `bash -n` passed, pip on the host would have taken an argument "n" → edit shell
  scripts with the editor tool and read the changed lines back with `cat -A` before committing.

- 2026-11-27 · User's rule (AGENTS.md): write only in the workspace; test only on the host (`check.py --host trainer`).

- 2026-11-27 · vert-20261127 moved between a host check and the ref update; a plain move would have dropped another
  session's commits → move a shared branch with `git update-ref <ref> <new> <old>` (compare-and-swap); on refusal
  rebase, check again on the host, retry.

## Appended since 2026-11-28, any area

- 2026-11-28 · A pair beat the 9B by +25 −3 and looked complementary → against Gemma alone it was +4 −2, and all six
  discordant cases were one server defect (recovery stuck, f1fb84e) → judge a pair against each of its members alone
  and against its own self-control (same model, same roles), and read the discordant cases before crediting anyone.

- 2026-11-28 · train-hard (the cases a 9B did not pass) inflates every gain over the 9B, and q8-full is saturated
  (9B 380, Gemma 381 of 384); the 9B against itself resampled moves 21 cases (+11 −10) → decide on a set chosen for
  no model (q8-train, 256), with the self-control as noise floor.

- 2026-11-28 · The second reader sent back a correct reply drawn from the attachment ("the document does not contain
  it") and the note's tail said "Correggi il documento": the 9B wrote into a read-only note → a reviewer reads what
  the writer read (read_in_sources), and a note's closing instruction follows its points: on the reply alone, no edit
  (4b970a3). A note's last sentence is an order; check it against every kind of point it can close.

- 2026-11-28 · Spark-X2.5-4B as the repair writer claimed replacements it never called, and with the 9B its review
  turned correct work partial (−21 +5) → a weaker model never writes over a stronger one's work; Spark reviews only.

- 2026-11-28 · `pgrep -f`/`pkill -f PATTERN` inside `ssh host "…"` matches the ssh's own bash -c (the pattern is in
  its command line): pkill killed its own session, pgrep always found something → match on a pid file or a unit name.

- 2026-11-28 · run.sh runs `$V/run.pre` before its bench, and a queue inside run.pre calls run.sh again → a run.pre
  installed while one runs is taken by the nested run.sh. Install the next run.pre only after the last nested run.sh
  has started, and check that nothing after it in the running queue calls run.sh.
- **Stop a nested experiment queue at a configuration boundary without losing the run in progress.** A `run.pre.ran`
  with `trap 'exit 143' TERM` and `trap restore EXIT` stops cleanly on `kill -TERM PID`: bash defers the trap until the
  foreground `run.sh` ends, then puts the source back. Pause the queue above it with `kill -STOP` and `kill -KILL` the
  shells that only wait (no EXIT trap runs, so `screen.sh` does not restart the production model). Never
  `systemctl stop` the queue's unit for this: it kills the whole cgroup, the measurement with it (28-11, phase B).
- **A saturated set cannot judge a pair.** When the single model passes 255/256, a pair can only tie or lose: write
  harder cases in the same schema and grader (evals/q8_hard.py), with a dev split for fixes and a held-out test split.

- 28-11 The production copy /opt/daylex/src/server/deploy/maintenance.sh predates the exemptions: its `on` sends no `exempt` and clears both. Change the message with a PUT /v1/admin/maintenance that sends back the `exempt` read from /v1/admin/overview (status), in a systemd-run unit with the API's EnvironmentFiles, holders never printed (.scratch/maint_message.sh).

## Appended since 2026-12-01, any area

- 2026-12-01 · The Bash tool's `grep -c $'\r' FILE` reported 519 "CR" in an all-LF provenance.py: on this Windows
  host it counts every line → count line endings as bytes (`open(f, 'rb').read().count(b'\r\n')`) before converting.

- 2026-12-01 · Inkling's appunti runs stuck with every document right → the reply check took the open document's own
  «(art. 1218 c.c.)», quoted, for words of art. 1218 (58 refusals; Qwen 3, the 9B 0) → a sentence citing no norm
  outside its quotes attributes none to them (provenance.py). Before blaming the model for a stuck run, read its final
  document and the refusal text.
- Counting a check's false refusals, set apart the cascades: after one false refusal the repair replies talk about it ("doc. 4 non è tra gli allegati…") and are refused again, so of 38 refusals left after a fix most vanish with the first. And a quote of the document checked against the document as opened misses one that runs across the run's own change: the document as the run left it is `checks.apply`, the one replay, never a second one (ti-lean-train31 01-12, articolo).

- 2026-12-02 · Every candidate (Inkling, Gemma, Spark, the 27-11 screen) was measured with production's KV q4_0,
  reasoning off and the server's sampling → the numbers said nothing about the models as their developers built them
  (Inkling's native NVFP4 experts run at 2-3 bit, Gemma's official setup is QAT with T=1.0) → before measuring a model,
  read its card, config and template and set precision, KV, reasoning, sampling and template as documented
  (src/reports/docs/modelli-2026-12-02), then change one variable at a time.
- 2026-12-02 · Chose Claude Opus as orchestrator on level-0 metadata, with a local fast writer and a larger local
  reviewer of another family, over making the biggest local model the orchestrator: the user's direction (rfc/050
  addendum 02-12); the reviewer attacks, the writer builds.
- 2026-12-02 · The 8-bit Inkling at ubatch 4096 loaded with room to spare and died mid-request (CUDA out of memory in
  cuMemCreate) → with op offload the CUDA pool grows while it copies the experts held in RAM; the VRAM read after load
  is not the peak → sample nvidia-smi during the request (speed_inkling.sh now prints the peak) and keep ~1.5 GB free.
- 2026-12-02 · Op offload was dropped for Inkling on the ~7 GB buffer #32910 reports with every expert in RAM → with
  the looped layers' experts on the card it cost 1.3 GB and, at ubatch 2048, read the prompt at 597 tok/s against 189
  without (the experts in RAM cross PCIe once per ubatch) → measure a flag in the layout you will run, not the one an
  issue reports.

- 2026-12-03 · The 9B + 9B control scored 0/256 and the 9B + Gemma pair lost its run_evals (0/30) → from 06:56 UTC
  every run ended model_error at the closing report (receipts.py: PlanningError, reportDelivered 0), because the
  experiment's worker.py turns every exception into "{}" and the owner's Claude login stopped answering (most
  likely its usage limit) → before reading a run's numbers, count outcome model_error and reportDelivered 0 in
  runs.jsonl and their first timestamp; a cloud failure invalidates the runs after it, not the model. The queue
  should stop at the first failed report, and the worker should log the exception class.

- 2026-12-03 · User's rule: while Daylex is in maintenance (nothing online), any test that needs the card may stop
  daylex-llm without asking again; the measure that matters is a leap over the agent the app showed. The queue now
  guards the cloud report (queue_lib.sh `unreported`: 3 runs with reportDelivered 0 move the variant aside and stop
  the queue) and the worker logs the exception class in its journal.

- 2026-12-04 · queue26 "ended" and "started" in the same second at 06:46 UTC and the LoRA training lost 5.9 h →
  unattended-upgrade (util-linux, openssl) ran needrestart, which restarts every service using an upgraded library,
  transient systemd-run units included (daylex-vert-train, daylex-vert-queue26, daylex-api) → the queue resumed by
  design, the training from step 0. Before a long job, read `systemctl list-timers apt-daily-upgrade.timer`; the
  lasting fix is a needrestart override for `^daylex-vert-` (host config: the user's OK first).

- 2026-12-04 · doc_extract's clean() reached the host with a raw zero-width space and control characters (ruff
  PLE2515; the 27-11 heredoc lesson again) → a Bash heredoc halves doubled backslashes, and the Write tool turns a
  backslash-u escape into the character itself → build an escape that must stay text with chr(92) in a script, and
  scan the touched files for code points below 32 and U+00A0, U+200B, U+FFFE before the host check.
- 07-12 OCR logprobs: llama-server (build 15fcfc7) returns pre-sampling logprobs for MiniCPM-OCR image prompts, draft-dspark included (probe in $F/logprobs). They do not flag misreadings. The model gives "D.Lys." p=0.9985, "-his" 0.9922 and the misread decimal dot ≈1.0. Catching even the least sure error (p 0.79) would also flag 2.9% of right tokens and 35 of 52 regions. A known-form check (doc_extract LEGAL_REFERENCE, GROUPED_FIGURE) catches these; confidence thresholds do not.
- 07-12 production is the November server (source 5d72f152bf6e). It has no doc_extract, agent_providers or MiniCPM OCR (/opt/daylex/ocr absent). Shipping a module therefore means shipping master's server, which is the rfc/064 release, not a drop-in.
