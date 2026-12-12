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

<!-- Rotated (224 lines, ~5215 tokens) to archive/lessons-0003.md; the 24 most recent of 50 entries were carried forward. Nothing was compressed — read the archive for the rest. -->

## Appended since 2026-11-27, any area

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

## Appended since 2026-12-07, any area

- 2026-12-07 · OCR logprobs: llama-server (build 15fcfc7) returns pre-sampling logprobs for MiniCPM-OCR image
  prompts, draft-dspark included (probe in $F/logprobs). They do not flag misreadings: "D.Lys." p=0.9985, "-his"
  0.9922, the misread decimal dot ≈1.0; catching even the least sure error (p 0.79) would also flag 2.9% of right
  tokens and 35 of 52 regions → a known-form check (doc_extract LEGAL_REFERENCE, GROUPED_FIGURE) catches these, a
  confidence threshold does not.

- 2026-12-07 · Production is the November server (source 5d72f152bf6e): no doc_extract, agent_providers or MiniCPM
  OCR (/opt/daylex/ocr absent) → shipping a module means shipping master's server, the rfc/064 release, not a drop-in.

- 2026-12-07 · Chose to keep MiniCPM-OCR over PaddleOCR-VL 1.6 and TeleOCR because, on our own pages, it reads best:
  97.98% exact on 147 hard pages against 94.70 and 92.40 (TeleOCR segmenting 94.96; McNemar p<1e-20), 99.88% on the
  everyday set (src/reports/docs/ocr-motori-2026-12-07) → OmniDocBench ranks do not predict Italian legal pages;
  measure a candidate on the fidelity bench before believing its card. A second engine as a cross-check caught under
  half of the silent errors and marked more right pages than wrong ones.

- 2026-12-07 · TeleOCR's next run failed with "Free memory on device 1.76 GiB": vLLM's EngineCore, a child process,
  lets the card go only after the service that started it has exited → in the unit's own script (not over ssh, see
  28-11) wait for `pgrep -f VLLM::EngineCore` to come back empty before starting the next engine. The local
  scratchpad was emptied mid-session by another Claude Code process → keep a copy on the host of every script that
  matters.

## Appended since 2026-12-08, any area

- 2026-12-08 · page_ocr 0.3.0 put `layout_provider` sixth in `Settings`; the OCR worker passed the fields by position,
  so `device` landed in it and the worker would not start ("Unsupported layout.provider: 'cpu'") → a new dataclass
  field goes last with a default, an adapter passes a module's settings by name, and a test fake of a constructor
  takes keywords only (`lambda **named: named`): the server test's `lambda *args: args` had hidden the break.

- 2026-12-08 · probe_d's dense tables said 512/640 and 134/800 → each table ran onto a second PDF page and only page 1
  was rendered → a synthetic page that must be one page is checked (`len(PdfDocument) == 1`) before its keys become a
  denominator.

- 2026-12-08 · Slot 12288 "fixed" the cut tables: 60x10 went 513 → 594/600, but at 3.2 and 2.8 pt the answer finished
  as garbage (132/700, 142/740) and the page said `read` → the cut was the only signal the page was unreadable; raising
  a limit can remove a signal. The loss was resolution (a whole-page crop in the SDK's 9 slices): 3 strips at the
  least-ink rows read 2597/2600 at slot 8192; 2 strips lost 210 keys on 70x8 and said `read`.

- 2026-12-08 · On CPU the dense tables came out `failed` at 188 s, and rfc/067 and rfc/068 wrote it down as a
  production limit → the queue exported OMP_THREAD_LIMIT=1 for the layout client, and the test llama-server (built with
  libgomp) inherited it, so it ran 1 thread of 8: 95% CPU, and the limit was in /proc/PID/environ → start a server
  with `env -u OMP_THREAD_LIMIT` (with_minicpm.sh). Before believing a CPU timing, check the server's CPU% and its
  environ. With 8 threads the same tables take 80-100 s, read like on GPU.

- 2026-12-08 · 3 strips read the synthetic cut tables (2597/2600) but on hard1's 84 real table pages lost 61 exact
  keys and 45 silently (23 pages worse, 9 better) → a band edge through a row, or a band without the header, loses
  data with no signal. A reread that replaces a flagged region needs a deterministic verifier (rows continuous,
  totals); without one it turns an uncertain page into a wrong `read`, like slot 12288. Measure a fix on real layouts,
  not only on the synthetic case that motivated it.

- 2026-12-08 · `uv sync --locked` refused the development environment after doc_extract 0.7.0 and 0.8.0 → uv.lock
  records the version of each module it installs from its folder → raising a module's version also means `uv lock` in
  src/server; test_layers now fails on a stale lock.

- 2026-12-08 · check.py failed once on the multi-page TIFF test ("foglio 3" read "foglio 2") → the test's OCR stand-in
  numbered sheets by arrival order, while the case file reads OCR_PARALLEL pages at a time (HEAD: 1/300 failures
  idle, 93/300 with 0-20 ms jitter) → a stand-in names the page from its input, never from the order calls arrive.

- 2026-12-08 · Chose to keep out of the graph, via sinapsi.json `ignore`, what no frontend reads or what is generated:
  binaries (fonts, images, ICC), lock files, Xcode projects, Flutter registrants, the client's goldens and fixtures,
  and the ARB-generated `app_localizations*.dart` (≈2400 getters, the three god nodes) → 19240 → 16740 nodes, 896 →
  778 artifacts, 64 → 0 binaries read. gen_dart.py's `*.g.dart` stay (34 nodes, the server contract on the client
  side). `.venv/`, `node_modules/`, `.dart_tool/` and `/.claude/` (worktrees) are named explicitly, not left to
  nested `.gitignore` files. `sinapsi build` refuses to overwrite the graph while the MCP runtime holds it ("receipt
  input-set digest mismatch") → the new ignore list takes effect when the runtime restarts.

- 2026-12-08 · Correction to the sinapsi.json line above: the runtime holding the graph is NOT why `sinapsi build`
  fails on .sinapsi ("ingestion region-transaction: receipt input-set digest mismatch or empty set"); it fails the
  same with no Daylex runtime running, and a changed ignore list over an indexed graph builds fine in a fresh --out
  (repro in the scratchpad) → the live graph's own state is the cause, not yet diagnosed. `sinapsi doctor` also
  reports .sinapsi/journal corrupt (truncated record). The 5.9 GB sinapsi-mcp runtime seen that day was
  chatstory_studio's: check a runtime's `--root` before blaming or stopping it.

## Appended since 2026-12-09, any area

- 2026-12-09 · The Windows updater check failed on runner image 20261207 ("The update window did not load", then "Updater
  did not acknowledge startup") → in Windows PowerShell 5.1 the first Utility cmdlet (`ConvertFrom-Json`, `Get-Date`,
  `Get-FileHash`) loads a module, 0.7-4 s cold, and the scripts had one before each deadline → on a timed path use .NET
  (`[DateTime]::Now`, NUL-separated text), and time each phase with marks before changing a wait. Starting the two
  PowerShells together made both slower (3-14 s), not faster. In a runner log the image version is the second
  `Version:` line; a newer image reaches `windows-latest` on a few runs in ten, so dispatch many.

## Appended since 2026-12-10, any area

- 2026-12-10 · After the rfc/113 code rollout, `uv pip check` failed on the host ("daylex-server requires
  bounded-planner") → rollout-api.sh swaps only /opt/daylex/api/daylex_server; the server's distribution (its
  dependencies, and a stale daylex_server copy in site-packages) comes from /opt/daylex/api/pyproject.toml, installed
  by install.sh → when a release changes pyproject.toml, install it there and `uv pip install --no-deps /opt/daylex/api`
  before removing a module from the venv; release_check `venvs` then passes.
- 10-12: install.sh (`rm -rf daylex_server`) dropped the admin console's link `admin_dist` on 09-12; admin.daylex.it answered 500 for ~15 h and three rollouts plus release_check said nothing. Now deploy/admin-console.sh is the one rule both replacers source, and release_check has a `console` section. A deleted account stayed among the maintenance exemptions and blocked every save of the list: deletion now removes it.
- 2026-12-10 · The desktop release of 43dd7ae stopped on macOS while its PR had passed: export_origin_test expected no
  text containing "KB", and the card showed the path of a random temp folder, daylex-exportRKBT2G → a test that
  asserts something is absent matches the thing itself (`\d KB`), never letters a random name or path can hold.
- 2026-12-10 · A module whose new version the server calls with a new argument (agent_providers 0.6.0, `on_text`)
  ships before the code rollout: copy its export to /opt/daylex/modules/<m> (old folder to api-backups), `uv pip
  install --no-deps` it into /opt/daylex/api/venv, `uv pip check`, then rollout-api.sh; release_check `venvs` proves it.

- 2026-12-12 (rfc/115, task_bench): a check that refuses a wrong figure cannot make the 9B count right: give the count (the day a term ends, the sum of the listed amounts), in the task or in the refusal. A refusal must say which words and what to do, or the same call comes back until the run sticks. A count the server writes is read as a fact of the case: never compute one the request did not ask to measure (a term to *give* is not a term that ran). A negative instruction that names the unwanted token primes it. A nullable field invites «null»: ask for a string and measure the prompt with a probe of N trials. A pinned prompt digest moves with every block the prompt includes. A bench check must ask for the product itself (a document written), or a list of facts passes for it. Tooling: the Bash heredoc collapses backslashes and can leave control bytes in a `.py`: write regexes with Edit/Write and scan the touched files for bytes below 32 before a host check.
