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

<!-- Rotated (218 lines, ~5208 tokens) to archive/lessons-0004.md; the 18 most recent of 41 entries were carried forward. Nothing was compressed — read the archive for the rest. -->

## Appended since 2026-12-07, any area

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

- 10-12: install.sh (`rm -rf daylex_server`) dropped the admin console's link `admin_dist` on 09-12; admin.daylex.it
  answered 500 for ~15 h and three rollouts plus release_check said nothing. Now deploy/admin-console.sh is the one
  rule both replacers source, and release_check has a `console` section. A deleted account stayed among the
  maintenance exemptions and blocked every save of the list: deletion now removes it.

- 2026-12-10 · The desktop release of 43dd7ae stopped on macOS while its PR had passed: export_origin_test expected no
  text containing "KB", and the card showed the path of a random temp folder, daylex-exportRKBT2G → a test that
  asserts something is absent matches the thing itself (`\d KB`), never letters a random name or path can hold.

- 2026-12-10 · A module whose new version the server calls with a new argument (agent_providers 0.6.0, `on_text`)
  ships before the code rollout: copy its export to /opt/daylex/modules/<m> (old folder to api-backups), `uv pip
  install --no-deps` it into /opt/daylex/api/venv, `uv pip check`, then rollout-api.sh; release_check `venvs` proves it.

## Appended since 2026-12-12, any area

- 2026-12-12 · rfc/115 task_bench: the 9B sent a refused total or date back unchanged until the run stuck → a check
  that refuses a wrong figure cannot make the 9B count right, and a refusal that names no words gives it nothing to
  change → give the count (the day a term ends, the sum of the listed amounts) in the task or in the refusal, and say
  which words and what to do.

- 2026-12-12 · The days block wrote «termine di 15 giorni (scaduto il 25/03/2025)» from each invoice's date for a
  diffida that *gives* 15 days, and the 9B wrote those days as the payments' due dates → a count the server writes is
  read as a fact of the case → never compute one the request did not ask to measure.

- 2026-12-12 · The value extraction returned «null» for values the answer stated (7/8 on a probe) → a nullable field
  invites null, and a negative instruction that names the unwanted token primes it → ask for a string, empty when
  absent, and measure a prompt with a probe of N trials before and after.

- 2026-12-12 · task_bench passed a «parere» that was only a list of the contract's data → a bench check asks for the
  product itself (a document written), not only for words the product would hold.

- 2026-12-12 · Two digest tests failed after a change to the days block → a pinned prompt digest moves with every
  block the prompt includes: read the new digest from the failing output. Tooling: the Bash heredoc collapses
  backslashes and can leave control bytes in a `.py` → write regexes with Edit/Write and scan the touched files for
  bytes below 32 before a host check.

- 2026-12-12 · Two 9B tasks run at once wrote at 29 to 37 tokens/s each against 58 alone → llama-server
  (`--no-kv-unified`) decodes in one batch only slots whose numbers follow one another, and it picks the slot itself
  → `Scheduler.row` asks `/slots` and places the lanes of one call in a free row (two side by side 58 each, four 51
  each). Before trusting a parallel design, measure tokens per second per stream, not the turn's seconds.

- 2026-12-12 · Bench full17 showed the candidate 20% slower, every generation at about 35 tokens/s → a user was
  testing in production, and the bench shares the production 9B → before a bench, check `/slots` and the
  `daylex-planner@` units (or stop daylex-api with the owner's OK), and read tokens per second before the seconds.

- 2026-12-12 · An answer said a decree served twelve days late was served in time, and the checks passed → the
  sentence named no page, norm or word of the case, so its origin was unknown and its dates were never read → a
  check keyed on a sentence's class skips what the classifier does not recognise: a sentence that counts a term from
  a date of the case is a claim on the case (`terms.counted_ends`, `provenance.validate_claims`).

- 2026-12-12 · A concurrency test passed, then failed with the same code (`peak == 1`) → its stand-in model waited
  only in the lane that happened to arrive second → a stand-in waits for «another one runs beside me» whichever
  arrives first (an event set when two are answering).

- 2026-12-12 · The checked tree and the staged tree had different ids with the same files → `check.snapshot` on
  Windows carries no executable bit (deploy/backup.sh 100644 against 100755) → compare with `git diff --raw
  <tree> <tree>` before suspecting the content.
- 2026-12-12 · una RFC rinviata perché «spostare una generazione fa perdere il prompt in cache» → l'affermazione non era misurata: llama-server riporta dalla RAM il prompt in qualunque slot → prima di progettare attorno a un costo, misurarlo con una sonda sintetica e leggere il sorgente della build in produzione (/opt/daylex/src/llama.cpp-*).
- 2026-12-12 · una sonda dava «il prompt in uno slot fermo non si ritrova altrove», un'altra il contrario → `--cache-idle-slots` salva gli slot fermi solo quando parte un altro compito → una sonda di cache deve fissare che cosa parte tra le due richieste.
- 2026-12-12 · chiamate lente anche con gli slot in fila → mentre uno slot legge un prompt gli altri scrivono 2 token/s (`--batch-size 2048`) → per capire una chiamata lenta guardare che cosa leggeva il vicino, non solo dove stava.

## Appended since 2026-12-14, any area

- 2026-12-14 · Every run of the app failed ("Non riesco a raggiungere") once rfc/117's resume header was added → the
  header was set after the request body, and Dart's request headers are immutable once the body starts → every
  header goes in `_post` before `write`; the test's server asserts the header it expects (run_resume_test).

- 2026-12-14 · The 7 export tests in test/document_export never ran in the desktop release since rfc/051 → the
  release's scripts/test.sh listed `test/*_test.dart`, so a test in a folder ran locally only → it now lists
  `find test -name '*_test.dart'` (bash 3.2 on the Mac has no globstar); a new test folder needs nothing.

- 2026-12-14 · A widget test awaiting a FutureProvider over a real file hung → under fake async, I/O started outside
  `tester.runAsync` never completes → start the change that triggers the provider inside `runAsync`, then pump.

- 2026-12-14 · rfc/117's client passed analyze and 859 tests on Windows and every desktop CI, and failed only the web
  job ("The getter 'headers' isn't defined for the type 'HttpClientResponse'") → on the web http_transport.dart swaps
  dart:io's HttpClient types for its own Fetch adapter, which has only what was used so far → a new dart:io member
  on a request or response goes into http_transport_web.dart too, and `python scripts/test-web.py` (Chrome) runs
  locally before the PR; web_compatibility_test now reads a response header.
