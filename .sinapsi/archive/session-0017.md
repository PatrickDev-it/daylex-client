# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (83 lines, ~4278 tokens) to archive/session-0016.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0016.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-12T10:10 -->
## 2026-11-12T10:10 — Diagnosi lentezza e risposta "tutta di botto" sulle chat dell’account di collaudo: testo trattenuto dal server fino ai controlli (regressione ~2 novembre), scheda norme e analisi seriali, filtro d'intento in loop di chiarimento

Obiettivo: capire perché le chat dell'account di collaudo (u_61c36cf3..., creato 11-11) rispondono lente e in un solo blocco, anche con documenti piccoli. Solo lettura: nessuna modifica a codice o produzione.
Fonti: runs.jsonl, operations.sqlite (requests), journal di paperagent-api e paperagent-llm, pacchetto API distribuito (20eb89b3564b) copiato nello scratchpad, client daylex-client.
Causa 1 (il "di botto"): runs.py nella versione distribuita scarta gli eventi text durante la generazione ("Draft narration stays private until the completed answer passes its checks") e invia solo ping; la risposta esce intera dopo gli hook post-risposta. Lo snapshot evals/out/deployed-package (2 novembre) faceva yield di ogni token; tutti i backup dal 2/11 hanno il buffering. Il client mostra i delta appena arrivano (agent_controller reply.add): il problema è lato server.
Timeline run 1 (148,6 s, PDF scansionato 114 pagine): intento 2,2 s, query plan 2,9 s, passo 1 prefill 7k token 14 s, buco di 15 s senza modello (ricerca allegati esclusa: 10 ms per query misurati su copia del fascicolo, copia rimossa), passi 2-3, risposta 852 token generata nascosta (36 s) visibile a ~81 s, poi scheda norme 1938 token in 67 s.
Run 2 (193 s): 4 passi strumenti ~32 s, risposta 1409 token (55 s) scartata da reply_provenance, riscritta 1382 token (56 s), visibile a ~149 s, scheda norme 1243 token 44 s.
Run 3 (116 s, outcome analysis): un solo JSON strutturato da 3087 token in 105 s con soli ping; scheda e sintesi arrivano insieme alla fine.
Chat documento piccolo (sentenza scansionata 37 pagine): 4 domande ("cosa mi sta dicendo ?", "la piu difficile", "quella legale", "questione legale") tutte classificate purpose=unclear capability=unavailable in ~2,6 s: l'utente ha ricevuto 4 volte CLARIFY_REPLY. Sono le uniche 4 unclear dal 5/11 nei log.
Upload: 95 s e 35 s sono OCR tesseract (PDF immagine) con ocr.WORKERS=2 su 24 core.
Intent gate p50 2,5 s seriale prima di ogni messaggio (prima 0,76 s).
Aperto: decisione utente sulle correzioni (stato di scrittura senza cambio protocollo, RFC per bozza in streaming ritrattabile, scheda norme fuori dal percorso critico, avanzamento analisi, fix del loop di chiarimento, worker OCR); causa del buco di 15 s non identificata.

<!-- sinapsi:entry 2026-11-12T10:16 -->
## 2026-11-12T10:16 — Loop di chiarimento del filtro d'intento riprodotto sul server: 10/10 unclear deterministici sulle domande dell’account di collaudo con la sentenza allegata; nessuna regola del prompt lo spiega da sola, causa di progetto (filtro bloccante senza uscita)

Obiettivo: dimostrare la causa delle 4 risposte di chiarimento ripetute nella chat del documento piccolo dell’account di collaudo (sessione .../766904dfc793, sentenza scansionata 37 pagine).
Fatti: la chat e stata cancellata dall'utente alle 10:06:14 (fascicolo rimosso), stessa sentenza ricaricata in chat nuova f18980c3fbad (fascicolo 8eaa0a...), dove "cosa dice la documetazione" passa come legal.
Riproduzione (/tmp/ceo_gate_probe_20261112.py, copia del fascicolo in /dev/shm, IntentGate reale del codice distribuito, stesso modello, temperatura 0, cronologia come la invia il client history.dart con CLARIFY_REPLY come turno assistant): "cosa mi sta dicendo ?", "la piu difficile", "quella legale", "questione legale" -> unclear 10/10 (2 ripetizioni ciascuna), con o senza allegato; "cosa dice la documetazione" -> legal 2/2. Il campione inviato al filtro mostra chiaramente una sentenza di Corte d'Assise (art. 575 c.p., parti civili).
Ablazione del prompt (/tmp/ceo_gate_ablation*_20261112.py): togliere "presenza di PDF" o "PRIMA le parole" non cambia nulla; togliere "etichetta" fa passare solo la prima domanda; togliere le tre insieme torna tutto unclear (decisione instabile); aggiungere una regola esplicita su allegati giuridici e risposta al chiarimento fa passare 3/4 ma "questione legale" resta unclear, anche senza la regola etichetta (ripetuto: identico).
Conclusione: la causa non e una frase del prompt ma il progetto: filtro LLM bloccante prima dell'agente, giudica lo scopo dalle sole parole, tratta allegati e cronologia come non affidabili, risposta fissa senza contatore ne uscita. Correzioni via prompt non sono robuste.
Copie del fascicolo in /dev/shm rimosse (verificato 0); script di prova lasciati in /tmp (solo codice, nessun dato). Nessuna modifica a produzione.
Notato e non analizzato: run "stuck" alle 10:10:54 nella chat da 114 pagine (82,9 s).
Aperto: decisione utente sulla correzione (RFC: unclear non blocca mai, niente secondo chiarimento, fascicolo giuridico = legal, eval di regressione con le 4 domande).

<!-- sinapsi:entry 2026-11-12T10:25 -->
## 2026-11-12T10:25 — Scansione di latenza e risposta "di botto" sul pacchetto deployato (rev 20eb89b3564b): solo analisi, nessuna modifica

Obiettivo: rifare lo scan riga per riga alla luce del report su latenza e risposta che arriva di botto (account di collaudo u_61c36cf3), ragionando al contrario del solito; panoramica con tutte le sfumature. Nessun codice o produzione modificati.

Metodo: pacchetto deployato scaricato in scratchpad (85 file, 18.356 righe, md5 identico a /opt/paperagent/api, rev 20eb89b3564b). Il grafo Sinapsi indicizza 3 copie e lo snapshot del 2 nov (49 file) e un'altra architettura: STRUCTURE absent, quindi get_node/get_neighbors danno posizioni e contenimento ma non chiamate; le relazioni le ho verificate con grep sul deployato.

Misurato da /var/log/paperagent/runs.jsonl (5.508 righe; unico titolare reale l'account di collaudo, 13 run il 12/11, 9 senza admission): quota modello 0.99 del wall, decode ~28 tok/s, prefill ~750 tok/s, cache hit 0.66, 2.3-4.4k token generati per run (100-160 s), gate d'intento mediana 2.6 s p90 3.7 s, 2 run su 9 stuck, reply_provenance scatta in 2 su 9 run di collaudo contro 42 su 5.509 negli eval.

Letto: runs.py (il buffering e voluto, commento nel codice; un solo evento text a fine turno), hooks.py (hook seriali, FollowUp rigenera tutta la risposta), pipeline/analysis (scheda norme: NORMS_MAX_TOKENS 2600, 3 campi da <=600 caratteri per norma, sintesi duplica il testo ufficiale gia nella riga, retry solo su norms_errors), scope.py (unclear -> CLARIFY_REPLY, nessun circuit breaker, gate sul modello principale: /health intentIsolated=false), gates.py (SEARCH_LIMIT e FINAL, looped>=3 e REPEAT>=3 danno STUCK), config/retrieval (case search rrf, tutti i chunk inviati a ogni query, servizio CPU seriale), ocr (WORKERS=2 ma CPUQuota 200% del servizio), client Dart (streamIdleLimit 3 min, doc del client ancora dice "streams while the model writes": contratto vecchio).

Verifica del buco di 15 s: journal del servizio retrieval letto, 1 riga oggi e 0 "warming": non logga per richiesta, nessuna metrica in /health. Ipotesi (warm-up privato a quanti di ~5 s, n=14 run con ricerche) coerente ma NON provata; probe sintetico non eseguito (tocca produzione, non autorizzato).

Aperto: nessuna delle sei correzioni e stata scelta ne applicata; il loop di chiarimento non e riprodotto con input identici (richiede requests/fascicolo della sessione di collaudo a T=0).

<!-- sinapsi:entry 2026-11-12T11:00 -->
## 2026-11-12T11:00 — Stress test of the live agent (32 cases, idle window) and admin "Come funziona Daylex" explainer: backend deployed, frontend on branch awaiting CI/merge

Goal: (A) advanced stress test of the production agent while nobody used it; (B) admin area explaining the product lifecycle to non-technical people, drag-and-drop editable, animated, shared on the server.
(A) ~/stress/stress.py on ssh gpu via https://api.daylex.it, 10:33-10:58, no real-user pause needed. Protocol 9/9; burst 3x200 + 2x429 with retry-after (cap correct). 11/32 cases fully green, 203/242 checks. Several grader misses are not defects (norms and attachments come from preflight retrieval, not logged as tools; O4 refusal is correct).
Real defects: N4 (non-existent art. 2999-ter) and C2 (40-day opposition deadline with August suspension) end 'stuck' with an empty reply; C1 computes legal interest at 5% instead of the MEF rates and gets the arithmetic wrong by 10x (50,14 instead of 501,37), with no deterministic check catching it; D4 says "L'atto è pronto" without calling create_document, and D2 turn 2 says a table was added without any tool call (false completion claims); the intent gate refuses legitimate web requests (W2 Cartabia news, W3 PEC address) and a long-history follow-up (L1). Latency: first text median 46 s / p90 121 s, turn median 81 s / p90 180 s.
Protocol notes: .exe upload accepted (pages 0), the 422 echoes the input. runs.jsonl today shows 35 stuck, 13 step_limit and 17 admission (mixed with tests; not yet attributed).
(B) Backend: OperationsStore.workflow/save_workflow (control table, revision, audit) plus GET/PUT /v1/admin/workflow with strict pydantic models, a 64 KiB body only for that PUT, 409 on a stale revision; tests in test_operations_api.py (16 passed).
Frontend: WorkflowView, StepDetail, WorkflowPresenter, DragHandle, MoveButtons, sortable.js (pointer drag followed on window: a DOM move drops pointer capture), workflow.js, workflow-default.js, routes /w/:track and /w/:track/presenta, nav "Come funziona", CSS section with reduced motion.
Verified: npm run build plus verify-admin-build OK; reproducible after a clean checkout; Playwright Chromium full suite 21+ green, workflow spec 15/15 over 3 repeats; impeccable detect []; screenshots at 1440/768/390 reviewed.
Deployed operations.py and operations_api.py (identical to main before the change) at activeRuns=0; backup /opt/paperagent/api-backups/workflow-20261112-105949; route answers 401 when unauthenticated; no errors in the journal.
Open: branch admin-come-funziona pushed, but GitHub Actions refuses to start (account billing). Merging to main (publishes the admin) needs the user's OK and working CI.

<!-- sinapsi:entry 2026-11-12T11:11 -->
## 2026-11-12T11:11 — rfc/039 deployed: no fixed reply; unclear reaches the agent; a model (main, Gemma CPU fallback in parallel) writes every refusal and interruption

Goal: user asked to remove every fixed/predetermined reply ("mai frasi prefatte"), with a small CPU-only Gemma as the guaranteed voice, after the intent gate answered the preview account four times with the same CLARIFY_REPLY.
Changed (work repo scratchpad/work/paper_agent_server, commits a26527a + operations sync):
- scope.py: unclear and classifier failure admit to the agent; only unrelated and missing operation stop. Four *_REPLY constants removed.
- voice.py (new): Say(Situation, facts) -> 1-2 sentences of JSON at temperature 0, max 320 chars. The main model and Gemma-4-E2B on CPU (paperagent-voice, 8085) start together; main wins within 8 s, otherwise Gemma's reply, with a warning log. VOICELESS is the only constant left.
- runs.py/pipeline.py/app.py/analysis.py/capability.py: every former canned text is now a Say. Edit facts are explicit: "modifiche già applicate e conservate nel documento: N (pagine)" / ": nessuna".
- scheduler.first_structured is a shared helper (capability gate + voice). config: VOICE_PORT+VOICE_MODEL set together or not at all. deploy: voice.env, paperagent-voice.service; install.sh/bootstrap.sh model_file.
Measured: Gemma alone inverts negative events ~5/20 ("documenti analizzati" for too_large), so it is fallback only. Main with explicit facts: 20/20 correct, p50 1.8 s, max 3.0 s, 0 silent. In sequence under load the fallback took 13 s, hence the parallel lanes.
Verified:
- pytest: 771 passed, 7 failed = the same pre-existing dart/admin failures. ruff clean.
- Staging 8795 canary 7/7; prod canary 7/7 twice (refusals 2.4-2.9 s generated; both preview scenarios answered by the agent).
Incident: the first rollout (11:05) came from the 20eb89b3564b snapshot and reverted the parallel session's workflow backend + admin_dist symlink. It was detected by diffing against the backup and redeployed at 11:08 with both restored. /v1/admin/workflow returns 200 again; admin 500s for ~3 min. Lesson added.
Open: real case-file replay not run (synthetic sentence used); staging state dirs /var/lib/private/paperagent-staging left in place; RFC prose-line warning only.

<!-- sinapsi:entry 2026-11-12T11:38 -->
## 2026-11-12T11:38 — Admin "Come funziona": mind map with draggable nodes and shared layout, review fixes, published live without CI (main 9f8b585)

Goal: put the admin "Come funziona" section online NOW (user order, autonomy granted), then the node-based DnD mind map of the product lifecycle the user asked for after seeing the list version.
Publishing without CI (GitHub Actions blocked by billing): the repo stayed private. Publish = local qualification, then ff-merge to main and push, then tar the admin_dist the CI way and run the installed receiver /usr/local/lib/daylex-admin-release/receive.py (identical to deploy/admin-release.py, sha 2a23fb2f) as root over ssh with SSH_ORIGINAL_COMMAND='publish <sha>'. It prints ADMIN_RELEASE_OK and carries the previous release's assets in the manifest.
Three publishes: ee1fd1c (list explainer); cb1c6a4 (review fixes: whitespace becomes spaces before save, because printable() rejects \n/\t/nbsp; one stable presenter forward button; persistent sr-only live region); 9f8b585 (mind map).
Mind map: src/mindmap.js (node keys '*', track, track/step; defaultLayout; place; pruneLayout called in saveWorkflow) and components/WorkflowMap.vue.
- Pan by background drag; zoom with buttons, Ctrl+wheel or pinch; Adatta fits everything; the opening view fits the width from the top.
- In edit mode, drag nodes or use arrow keys (Shift = 80px); Disposizione automatica resets the layout.
- Curves light up to the chosen step; the active track's curves flow.
- The view toggle Mappa/Elenco lives in ?vista; the list is the default under 800px.
Backend: Workflow.layout dict[node -> (int,int)], |coord| <= WORKFLOW_LIMITS['coordinate']=20000, model_validator refuses unknown nodes. Deployed operations_api.py only. Backup in /opt/paperagent/api-backups/mappa-20261112-113605; owner is uid 197609, so install with numeric -o/-g. Restarted at activeRuns=0.
Verified:
- pytest operations_api/operations/admin_release/protocol: 70 passed, 1 skipped.
- Playwright: 74 passed on chromium, firefox and webkit, plus 8 workflow specs x 3. The webkit secure-cookie test fails identically on main (environmental).
- Prod PUT with a valid layout and a stale revision gave 409; an unknown node gave 422; revision stayed 0.
- A live browser login on admin.daylex.it showed 27 nodes, a step selected, no page errors.
Open: on short viewports the selected node is revealed at the frame edge, which may be below the fold (cosmetic); test_protocol needs paper_agent/lib in the sparse checkout.
