# Lessons

One line per thing this project already learned, so nobody learns it twice. Consult it
before re-opening a settled choice or debugging something familiar; append, never rewrite.
A big, irreversible architectural decision goes in `adr/` instead.
Pitfall lines read `symptom → root cause → fix / how to avoid`; decisions `chose X over Y because Z`.
(2026-11-12: the one rewrite so far removed 4× duplicated entries and split Pitfalls by area; what it
had dropped was restored the same day after an audit. Append from here on.)

## Decisions — the reasoning that must survive, not the diff

- 2026-10-27: kept every post-reply check over cutting some, because only ~5 % of runs are sent
  back (~5 s each), mostly by `claims`; runs.jsonl `claims` now names the sub-check — cut on that.
- 2026-10-27: declined moving the case file before the history (rfc/003 B): the FASCICOLO block
  changes every turn, so the saving is ≤ ~1 s of prefill per turn.
- 2026-10-27: rejected observation masking (rfc/004) over summary_only: where it fired the model
  re-searched what it had read (1.5–3× steps, up to 2× prompt tokens, same memo checks).
- 2026-11-12: measure before trimming prompts: dropping `sintesi` from the norms card saved 12 % of
  tokens, not the estimated third (the model wrote longer `collegamento`/`perche`) and flipped one
  "piena" to "dubbia". Not applied. Weak evidence: T 0.3, few synthetic cases, no repeat to size noise.

## Pitfalls — app and conversation

- 2026-10-26 new chat opens with "Q3…" → NewChatView defaulted to the project's first document →
  no default; a new chat holds nothing the user did not pick (session_isolation_test).
- 2026-10-26 agent cites other chats → no leak in sessions, history or llama slots (6/6 clean); the
  carrier was that default document → assert on AgentRequest, not on the UI hint.
- 2026-10-26 widget tap does nothing → `enterText` does not rebuild → `pump()` before tapping a button
  whose enabled state follows the text.
- Frozen blurred window = lifecycle stuck hidden (frames off); input or a runner wake signal proves
  it visible: push resumed.
- No cross-chat memory exists: other chats' facts enter only via what the app sends; a prompt rule
  only makes the refusal explicit.
- Legacy cleanup deletes only known ids, by the file's one owner (ChatArchive), never orphans:
  recovery needs them.
- A warning for the user shown verbatim to the model becomes an order to hedge: render it apart.
- 2026-11-02 Ciarlo conversations passed suites but reply_provenance's claims regex read negated
  edits and citation fixes as edits: test multi-turn goals and repairs, not only isolated hooks; a
  validator's note never replaces the current user goal.
- Source navigation uses exact unique case-file names/aliases, never fuzzy search; aliases also
  reserve names, or a later upload silently captures an old citation.

## Pitfalls — agent loop and checks

- A loop guard reading only executed calls misses gate refusals: key repeats on (call, refusal), and
  stop on that.
- 2026-11-02 status constructors passed while NDJSON leaked internal labels: test every serializer
  at its boundary, both through the same public-event projection.
- 2026-11-02 a Library figure passed as an invoice amount (`read_in_sources` lost the consultation
  type): type at entry, verify each value in its own evidence class.
- 2026-11-04 invoice 1000 / deposit 200 → correct 800 but stuck: the gate compared literal digits
  only. Separate bounded arithmetic from documentary fact; test useful success, not only misses.
- 2026-11-12 two predicates for one concept diverge: the stream gate used writes() while the memo
  rule used MUTATING, so a memo streamed after remove_block. One helper (checks.edits) per concept.
- 2026-11-12 (rfc/040) shown text is never retracted: judge the WHOLE reply on every prefix, never
  cut generation on a probe hit; rules a repair cannot change judge only hooks.unread (the
  pessimistic memo hold stopped 4/4 answers on staging). Measure `held` per check before deploy.
- 2026-11-12 llama b1-7fe450e: `tool_choice: "none"` with tools listed keeps the cache (prompt_n 4)
  but the model WRITES `<tool_call>…` as content. Never show it; only a closing note makes it
  answer (`runs.ANSWER_NOW_NOTE` + `TOOL_MARKUP` guard). It fires on the first refusal AFTER the
  closure (the 3rd overall), and never once the run has changed the document.
- Hook generators: log diagnostics in finally — the consumer may close after the first FollowUp,
  so code placed only after the loop never runs.

## Pitfalls — evaluation and measurement

- 2026-10-27 eval +25 % wall after a prompt change → every run decoded slower; llama is not
  batch-invariant → judge prompt changes by isolated T=0 A/B on llama (bench_tools), never one window.
- A numeric eval checks the whole word («cinquanta» accepts «cinquantadue»); test doc and answer.
- A semantic audit includes request and open-document facts; an insufficient verdict from an omitted
  source is not a quality score. Keep the judge observational while nonliteral quotes and unsupported
  contract assumptions persist.
- 2026-11-04 four LLM slots ≠ four requests per holder (Capacity: 3/holder, 12 total): one free
  worker can drain a dataset with 429s while 3 wait. Split attempts, completions, valid throughput,
  success/fail quantiles (an overall p95 over fast refusals misleads); use distinct lab identities,
  keep the expected 429, never lift the limit for a bench.
- 2026-11-04 count parity ≠ competence: declare families, operators, splits, missing gold. TRACEABLE
  is not entailment (672 structural passes beside 192 traceable negatives); a smoke grepping 'non'
  does not certify legal modality ('non deve' vs 'vietato').
- 2026-11-11 a test passing on first run proves nothing until a mutant of its branch fails it (1 of
  37 mutants exposed an accidental pass: two citations of one article deduplicated to one element).
  2026-11-12 an audit's 10 mutants of the answerNow/prewarm/progress patch: 3 survived (fixed b4cb1dc).
- 2026-11-12 preview latency: decode is 0.99 of wall (~28 tok/s, 2.3-4.4k tokens/run), not buffering;
  streaming changes perception, not duration. Measure with production env (rrf via CPU service) on
  the deployed package, never the graph (it indexes 3 copies; the 2 Nov snapshot is another design).
- 2026-11-12 a report on an older snapshot (20eb89b3564b) proposed fixes for removed code
  (CLARIFY_REPLY, rfc/039): triage every proposal against the live source first.
- 2026-11-12 a fix proven by tests and a synthetic bench is not "verified in production" until a real
  run fires it (answerNow: 0 real triggers after deploy). Synthetic first-text 3.2-10.9 s vs the preview participant's
  real streamed runs 17-41 s: report real runs apart from benches.
- 2026-11-12 14 of 15 runs.jsonl lines after the deploy were our own benches on production while a
  user worked: bench on staging; on production only canaries, with activeRuns=0 checked and logged.

## Pitfalls — retrieval and sources

- 2026-11-01 Normattiva GET with `Content-Type: application/json` → 409: send it only on POST. Only a
  404 proves an article absent; 409 and others are retried and logged as gaps, never as absent norms.
- 2026-11-04 count(*) on external-content FTS reads the source table, so an empty index looks
  complete; use integrity-check rank 1 and test changed content without reindex.
- T03: carry the historical date to retrieval, verifier and cards, no current fallback even in the
  checks; keep whole quotes when splitting sentences (an inner full stop must not turn off the literal
  check). A validity date is exempt from operational data only if it equals the resolved as_of (RFC029).
- Embedding: dedupe within a batch; resumable checkpoint; published index immutable.
- Invented quotes: no entailment, even in shadow. Hash/span do not prove applicability.
- P1: a short PDF with a text layer may also OCR on GPU; keep its advisory source conflicts and mark
  OCR doubt instead of excluding the whole document.
- Act dates are verified in the URN and only in the parsed citation span; adding them to general
  normative values would legitimise invented deadlines. Test a wrong date present in the body.
- 2026-11-12 private case search: the CPU service answers one request at a time and a waiter gives up
  after 1 s (busy); a 400-chunk case made the first two searches wait 5 s then fall to bm25. A warm-up
  in 5 s slices would starve the run's own searches: warm in batches of 24 and let searches take bm25 at
  once while their case warms (`case_retrieval._warming`). Rate from the production journal: 320 chunks
  in 16-19 s (17-20/s, not the probe's 33), so WARM_LIMIT_S 180 covers ~3000 of the 5000 chunks allowed.

## Pitfalls — deploy, host and packaging

- 2026-10-27 own ssh shell killed: `pgrep -f "port 8790"` matched the bash running it → kill the
  recorded pid only, never a pgrep -f result.
- Windows PowerShell needs `Add-Type -AssemblyName System.Security` for `ProtectedData`. Before a
  deploy back up the code; after, smoke test and hash the installed modules.
- "Damaged" DMG not reproduced: sign nested code before the app, verify DMG and zip; keep quarantine.
- 2026-11-02 IntentGate sat on the primary Scheduler while only the older CapabilityGate supported a
  small endpoint: verify the real service dependency and per-phase accounting; a config name or a
  staging port on the same GPU is not isolation.
- 2026-11-04 HTTP 200 after rollout did not prove the code: umask 077 hid the package, Python used
  site-packages. Normalize permissions before swap, compare /health fingerprint (ADR009).
- 2026-11-07 (RFC036) test the real updater after its caller dies, not only mocks: detached PowerShell
  did not start on Windows (pipe + start ack fixed it); PS7's PSModulePath breaks PS5 modules, use the
  system ones. Fixtures: success, tamper, rollback, cancel.
- 2026-11-07 universal `otool -L` prints one header per arch: filter indented deps, refuse failed or
  empty inspections (diagnostics/test_macos_runtime.py). `/c/...` in GITHUB_PATH works in Git Bash, not
  PowerShell: use `cygpath -w`; ship referenced test fixtures in allowlisted CI exports.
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
  "1-36"` from the user's spoken count and reports "tutte le 36"; the summary's "righe dati 1-36 di 37" is not read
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
- 2026-11-21 GUI tests never on the user's PC: driving their mouse and keyboard (SendKeys, SetCursorPos) takes their machine away. Run the app in one VM per OS on the dedicated server (45.155.175.129) and drive it from QEMU (QMP input, screendump); builds on the PC are fine, they touch no input.
