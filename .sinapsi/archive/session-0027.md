# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (200 lines, ~4402 tokens) to archive/session-0026.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0026.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-27T16:01 -->
## 2026-11-27T16:01 — Verticalizzazione: 12936c7 (revisione = modifica) e 58e845f (testo dato alla lettera scritto come dato) sul ramo e sul trainer per fix13; i 18 errori Gemma rigiocati sul codice attuale passano

Goal: carry the remaining Gemma 4 12B q8 failures to a fix before fix13 measures, and keep the host in step.
- 12936c7 (committed earlier, synced now): requested_target makes a revision with no target an edit; runs.py:267
  passes public_goals. Synced to $V/src23 and stage23; run.pre header names it.
- Gemma rerun (fix12-gemma4-12b, own bias) at 294/384 at 15:50: 18 failures. Replayed each failure's recorded calls
  through fix_call/review_call + content_checks on current code: 15 pass (e48ce65 wrapped blocks covers the
  obligation_gap/temporal/extract empty paragraphs), responsabilita-review is the 12936c7 case, locazioni-extract
  ("riconsegina") is refused by the bcfb334 gate, societario-create ("all' assemblea") was caught by nothing:
  fold() equates it with "all'assemblea" while the bench compares literally.
- 58e845f: as_given (checks.py) rewrites, before the app sees the call, every passage of >=5 words the request
  gives word for word (given_verbatim) that the call holds in another spelling or with a slip, keeping the opening
  case; never replace_text's find. textmatch.quoted_bounds is quoted_span's match position (quoted_span now uses it).
  Called in dispatch._fixed after fix_call with plan.asked_request. First version (any length, edge cuts allowed)
  rewrote 6 passing calls wrongly («Stato: unknown» matching 'uno stato "unknown"', a literal backslash-n); with >=5
  words and no edge cut it rewrites exactly the 2 failed Gemma calls of 762 fix12 calls (386 9B, 376 Gemma).
- Verified: 6 new tests in test_edit_scope.py; mutation (call removed) fails the e2e test on "all' assemblea";
  full suite 1671 passed, 21 skipped; ruff clean; LF. Synced to src23/stage23 (sha match), stage23/COMMIT 58e845f,
  run.pre header "fix13 measures 58e845f" installed atomically (sha 30d83d4d), run.pre not yet started.
- Found: Bash heredocs on this PC collapse "\\" to "\" before Python reads them; scripts with backslashes go in a
  file (Write), not a heredoc. The earlier literal-"\n" counts over final documents were invalid; redo from a file.
- OCR CPU results read from $V/ocr (out/, out-cpu/, out-cpu-minicpm/ report.json) for the user's status report.
Open: Gemma rerun end, Spark, OCR GPU, Inkling, fix13 compare; literal "\n" count; rfc/060 decision.

<!-- sinapsi:entry 2026-11-27T21:36 -->
## 2026-11-27T21:36 — rfc/061 accettata: doc_extract e embedded_browser estratti come pacchetti (ramo locale modules-20261127, 8638227 e d6bb606), il server e l'app ne sono gli adattatori

Goal: the user's 27-11 request to build the three reusable modules (document reading, in-app browser, multi-provider
agents) as general packages and centre the product on them; rfc/061 accepted with the user's approval.
Worktree C:\Users\Patrick\Downloads\Daylex-modules, branch modules-20261127 on vert-20261127, local commits only:
- 6ebcd34 (earlier) agent_providers 0.1.0; bounded_planner takes the model from its caller.
- 8638227 doc_extract 0.1.0: casefile readers (formats, guard, office, ooxml→docx, rtf, mail, markup, signed,
  text_quality→quality) moved to src/modules/doc_extract; Locale catalogue (English default, Italian shipped,
  validated at construction), keyed Problem/Refused/Damaged, LibreOffice dataclass run only when passed, samples.py
  (was tests/fixtures/formats/builders.py). Server casefile/formats.py is the Italian adapter (MAX_DOCX_XML_BYTES 60
  MB, soffice_path/_profile_template discovery, converter(), read/read_docx/docx_tables, MARKER, ATTACHABLE);
  fascicolo/excerpts use it; pyproject pythonpath + install.sh doc_extract[ole,heic]; test_layers casefile declares
  doc_extract; gen_dart takes pyproject's pythonpath; check.py tripwire rejects product names in src/modules and
  src/client/packages; practice + AGENTS.md name the package homes.
- d6bb606 src/client (for daylex-client): embedded_browser 0.1.0 in src/client/packages (subagent), app consumes by
  path; client analyze.py/test.sh/release.yml cover every package with its own lock; three comments made neutral.
Verified: golden replay of 1,319 recorded reader calls through the adapter: 1,302 identical, 17 differ only where a
test replaced a limit/converter/openssl (covered by module tests). doc_extract 150 passed with real LibreOffice
(SOFFICE + SOFFICE_PROFILE_TEMPLATE); modules area checks OK; server 1,553 passed / 22 skipped, 6 test_backup
refused (C: 5.8% free < 15%); ruff clean; tripwire 0. Package 58 tests, analyze clean, pub get --enforce-lockfile
OK; subagent: app 796 tests, WebView2 integration 6/6, Windows debug build.
Open: gen_dart --check fails identically on the base (tool_specs, agent_protocol stale, tool_cases differs);
macOS/Linux not built; no live provider SDK calls; client part must land in daylex-client first. adr/024 written.

<!-- sinapsi:entry 2026-11-27T22:23 -->
## 2026-11-27T22:23 — Moduli rfc/061 nel ramo di rilascio vert-20261127 (a2362ee): check.py --host esegue i controlli sull'host dedicato e lo lascia pulito, deploy/modules.txt elenca i moduli, AGENTS.md fissa dove gli agenti scrivono e testano

Goal (user, 27-11): bring the rfc/061 modules into the coming release now; never write outside the workspace; make
module use and improvement part of everyday work; test only on the dedicated host and leave it clean.
Changed on vert-20261127, rebased over daylex-90's 3d64deb and moved by CAS update-ref:
- 976788f agent_providers, 15d1218 doc_extract + casefile/formats.py adapter, 43de051 embedded_browser package
  (cherry-picked from modules-20261127; that branch and modules-integration are deleted).
- a93108d web_search: one `async with` for deadline, client and stream (SIM117 under the host's ruff 0.16.10).
- a2362ee check.py --host <ssh> / --areas: snapshot through a temporary index (untracked included), git archive over
  ssh into /tmp/daylex-check-XXXXXX with trap rm, venv like install.sh under the lock's pins, every area and cross
  check at nice 19 / ionice idle; the tripwire runs locally and rejects product names in src/modules and
  src/client/packages. deploy/modules.txt is the one list of modules + extras (install.sh and the host check read
  it); gen_dart takes the server's pythonpath from pyproject; olefile/pillow-heif become doc_extract extras.
- AGENTS.md «Where agents write and test» (branch and main checkout): workspace-only writes, worktrees under
  .claude/worktrees/, host-only tests, module-first changes with version and README. practices/reusable-modules.md
  names both module folders, stable outcome codes, no program the caller did not pass.
- rfc/061 Decision records the integration (compressed its Context to stay under 4000 tokens); three lessons:
  heredoc backslash in install.sh, the user's rule, CAS ref moves (rewrapped; the rule line shortened to fit).
Verified: `python check.py --host trainer` at a2362ee — modules 150 passed with the real soffice + unittests OK;
server ruff clean, 1637 passed / 1 skipped; only red is gen_dart --check, already red on the base. Afterwards no
/tmp/daylex-check-* folder and no leftover process on the host. install.sh lines read back with cat -A.
Cleanup: Daylex-modules and .claude/worktrees/modules removed, this session's scratchpad emptied (0 entries); other
sessions' scratchpad checkouts (1c816170, 02b48f4b) left untouched.
Open: client part must land in daylex-client main; gen_dart regenerates with the client release; macOS/Linux builds,
live provider calls and the browser package on web unverified. No push, no deploy.

<!-- sinapsi:entry 2026-11-28T16:41 -->
## 2026-11-28T16:41 — Verticalizzazione per ruolo: pipeline del revisore (cattura, lettura del teacher, dati SFT) e coda 19 che addestra Gemma 12B scrittore e Spark 4B revisore e misura le coppie contro il 9B verticalizzato

Goal (user, 28-11): verticalize the 12B and the 4B each in its own role before any pair is compared with the
verticalized 9B; no deadline, Daylex stays in maintenance until quality decides; harness generalized, model verticalized.
Changed on the trainer ($V=/srv/daylex/experiments/vert-20261127; local mirror in .claude/worktrees/vert/.scratch):
- bench.py --review-capture: the partner reads every run as in a pair, nothing goes back; reviews.jsonl keeps the
  partner's messages, answer, kept rows and change per review.
- read_reviews.py: any model's reading of captured reviews with the partner's own schema, sampling (kit/llm.SAMPLING
  + pair.SAMPLING) and language bias (--bias, vocab-checked through /props); --resample for the teacher on failed work;
  prints READ-DONE (specificity on passed work, sensitivity on failed work, void rows, errors). Replaces teach_reviews.py.
- reviews.py: reviewer SFT rows from the teacher's readings that agree with the outcome (empty answer on passed work,
  the teacher's rows that each stand alone under pair.validate on failed work), empties capped at 1:1, the capture
  partner's false alarms first.
- llm.sh (serve, bias_for) extracted from run.sh and sourced by it; lora.sh (trainx, to_gguf); chain_probe.sh
  generalized to any model with a PROBE PASSED/FAILED verdict and a long-example memory pass.
- queue19.sh written and started (waiting on queue16c); queue17.sh now waits for queue19 (started, waiting).
Verified: bash -n + shellcheck clean; llm.sh bias_for resolves the bias of Spark, Gemma, 9B and 27B offline;
review_probe (synthetic, Spark on CPU): read_reviews -> READ-DONE -> reviews.py -> one SFT row, end to end; base
Spark raised a false alarm on the passed synthetic case, the behaviour the reviewer's training targets.
Measured: r30-9b full harness 243/256 on trainhard-dev against r30-9b-lean 211 (run_evals still running).
Open: queue16c (9B QLoRA) then queue19's stages; the dateless maintenance message awaits the user's OK.

<!-- sinapsi:entry 2026-11-28T16:48 -->
## 2026-11-28T16:48 — Messaggio di manutenzione senza data, sul lavoro in corso (Claude, banche dati nel browser integrato, agente più risolutivo, app più intuitiva); le due esenzioni mantenute

Goal: the user approved a dateless maintenance message and asked for one that says what is being built: Claude, access
to one's own databases from the integrated browser, a more decisive agent and a more intuitive app.
Found: the production copy /opt/daylex/src/server/deploy/maintenance.sh is older than the exemptions (its `on` sends
no `exempt`, so running it would have cleared the two exempt holders); the repository's maintenance.sh passes them.
Changed: one PUT /v1/admin/maintenance from a systemd-run unit with the API's EnvironmentFiles
(.scratch/maint_message.sh): it reads the current exempt list from /v1/admin/overview and sends it back unchanged,
holders never printed, and refuses if maintenance were off.
Verified (command output): before "True 2 exempt; Manutenzione programmata fino a lunedì 30 novembre 2026 alle 10:30
(ora italiana)."; after "True 2 exempt; Daylex è in manutenzione: stiamo integrando Claude e l'accesso alle proprie
banche dati direttamente dal browser integrato, e stiamo rendendo l'agente più risolutivo e l'app più intuitiva.
Daylex tornerà disponibile al termine delle verifiche."; /v1/client/status serves the new message.
Lesson appended (the stale production maintenance.sh). Open: the production deploy copy is updated with the next
server release; the queues (16b, 16c, 19, 17) run unchanged.

<!-- sinapsi:entry 2026-11-28T20:25 -->
## 2026-11-28T20:25 — Addestratore trainx: il 9B, il 12B e il 4B addestrano sui loro esempi più lunghi (~18k token) nei 16 GB; coda 19 riavviata con il 9B verticalizzato

Obiettivo: far addestrare ogni modello sui suoi esempi più lunghi (critica 3: perdita di contesto nelle chat lunghe) e riavviare le code.
Diagnosi misurata (mem_probe.py, snapshot dell'allocatore all'OOM):
- l'addestramento 9B di queue16c (train.py) perdeva 383 finestre in 17 passi: imparava solo gli esempi brevi; fermato.
- 9B: con offload, OOM a 19k; tabella embedding in host (--cpu-embeddings, testa non legata): 19k a 14,36 GiB.
- 12B Gemma (testa = embedding): l'OOM era la ricomputazione di un layer; 1,8 GiB erano copie float32 dell'input fatte dal cast di peft; MLP 3x0,5 GiB.
Modifiche in trainx.py (vert .scratch e $V):
- mixed_precision(): gli adattatori moltiplicano in bfloat16 con pesi/gradienti float32 (cast_input_dtype_enabled=False), per tutti i modelli.
- --mlp-tile N (MLP a tile checkpointati), --cpu-embeddings, gestione OOM Triton, --max-oom, remote_class() per i pesi legati di Spark.
- lora.sh to_gguf: config senza quantization_config per la base nf4 di Gemma.
Verifica: probes.sh (chain_probe: addestra, converte, serve con --lora, risponde, poi 12 esempi più lunghi senza OOM):
- 9B PROBE PASSED (picco 11,4G, ~36 s/esempio da 18k); Gemma PASSED (14,3G, ~150 s/esempio); Spark PASSED (11,5G).
queue19.sh: probe e addestramento del 9B con trainx (lora-9b), N9 da lora-9b, misura v-9b-full (server completo), pairs.py contro r30-9b-lean/r30-9b.
Avviati daylex-vert-queue19 (catture c-*-lean su trainhard-train in corso) e daylex-vert-queue17 (in attesa di queue19).
Aperto: queue18 (test) da riscrivere senza scadenza dopo i risultati dev; pulizia mem_probe.py, probes.sh, log vecchi.

<!-- sinapsi:entry 2026-11-30T00:44 -->
## 2026-11-30T00:44 — Ruoli invertiti in coda: queue20 verticalizza Spark 4B come scrittore e Gemma 12B e 9B come revisori, misura le coppie con riparazione e riesecuzione del modello grande; helper delle code in queue_lib.sh

Domanda dell'utente: perché lo scrittore è il modello grande e il revisore il piccolo, quando speculative decoding e simili fanno il contrario.
Criterio usato finora (rfc/060 §8, fase A): Spark base da solo 108/166 contro Gemma 160 e 9B 140; come scrittore di riparazioni dichiarava sostituzioni mai chiamate; sui casi di addestramento q8 Spark 194, 9B 373, Gemma 417. Ma erano misure del 4B base, mai verticalizzato come scrittore.
Letteratura verificata: speculative decoding garantisce la distribuzione del modello grande (verifica per token, diversa da una revisione a fine corsa); Minions (ICML 2025), COPE (2025) e il sistema multi-agente di Anthropic (Opus guida, Sonnet esegue) danno ragione allo schema piccolo esegue, grande supervisiona; 'Variation in Verification' (2025): gli errori dei generatori deboli sono più facili da trovare.
Fatto:
- queue_lib.sh: helper di queue19 spostati senza modifiche (diff verificato), più hold_source/restore che dicono "QUEUE ended" a ogni uscita (simulato in locale: scambio e ripristino di src, uscita con run.pre).
- queue19.sh ora carica queue_lib.sh (l'istanza in esecuzione resta sul vecchio inode, sostituzione atomica).
- queue20.sh: probe e addestramento di Spark scrittore (lora2, 20480 token, ripiego 16384), di Gemma e 9B revisori (reviewer/sft.jsonl); su trainhard-dev v-spark-lean, v-sg-review-lean (revisore Gemma), v-sg-rrf-lean (Gemma con adattatore scrittore: review, repair, fallback), v-s9-review-lean, v-s9-rrf-lean, controlli v-ss-review-lean e v-ss-rrf-lean; pairs.py contro v-9b-lean, v-spark-lean, v-gemma-lean; complement.py.
- queue17.sh attende anche "queue20 ended"; unità queue17 riavviata (era ancora in attesa), queue20 avviata; checksum locali = trainer.
- Controllo orario aggiornato (cron 8b7ce7ac) per queue19, queue20, queue17.
Stato: Gemma scrittore al passo 200/424 (val_loss 1,08 → 0,28 al passo 106), fine stimata ~24:00 UTC del 30-11.
Aperto: rfc/060 §7-8 da aggiornare con i ruoli invertiti e i numeri.
