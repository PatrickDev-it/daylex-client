# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (195 lines, ~4250 tokens) to archive/session-0004.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0004.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-02T00:08 -->
## 2026-11-02T00:08 — Valutata readiness Daylex per provenance mirata con cinque filoni di ricerca primaria e tradeoff di overrefusal

Richiesta: valutare readiness Daylex e tradeoff del provenance guard senza soffocare il modello.
Sinapsi start_task e instructions letti; nessun codice modificato.
Cinque assi analizzati: architettura, rumore retrieval, overrefusal, verifica post-output, metriche.
Codice: admission._sources recupera fonti giuridiche senza chiamata modello.
context.user_message separa fascicolo utente e FONTI VERIFICATE.
analysis.validate_analysis già valida quote fattuali su documento/pagina e norma presente nel catalogo.
gates.first_refusal ha budget per certi controlli; hooks.follow_up ammette una correzione per hook.
admission.fit taglia contesto per budget: aggiungere un grosso blocco di provenance avrebbe costo cognitivo e di token.
read_in_sources unisce fonti legali e consultazioni; checks.invented ammette importi dalle letture.
Risposta finale manca audit generale della provenienza; nessun test A/B specifico per conflitti fonte-fatto.
Research 1: Self-RAG ICLR 2024 trova retrieval fisso irrilevante dannoso per versatilità; selezione adattiva.
Research 2: Lost in the Middle TACL 2024 mostra degrado con evidenza centrale in contesti lunghi.
Research 3: OR-Bench ICML 2025 documenta overrefusal di guardrails non calibrati.
Research 4: RARR ACL 2023 mostra revisione post-hoc con miglior attribuzione e limitata alterazione del testo.
Research 5: ALCE EMNLP 2023 separa fluency, correctness, citation quality nella misurazione.
FACTSCORE EMNLP 2023 argomenta claim atomici anziché giudizio binario su intero output.
Astute RAG ACL 2025 descrive conflitti tra conoscenza interna e retrieval, con consolidamento source-aware.
NeurIPS 2023 avverte che CoT esplicite possono rappresentare male la vera causa della risposta.
Deduzione: integrazione modulare medio-alta; enforcement universale non pronto senza claim typing e benchmark.
Raccomandazione: provenance sidecar, verifica selettiva finale di fatti e norme, ipotesi lecite etichettate.
Avvio shadow mode e A/B su tasso errori, falsi blocchi, completezza, fluidità, latenza e costo.
Nessuna percentuale prestazionale inventata: Daylex non ha ancora A/B per questo requisito.

<!-- sinapsi:entry 2026-11-02T00:12 -->
## 2026-11-02T00:12 — Analizzato l'impatto della separazione di provenienza tra fascicolo e RAG legale e definita la roadmap delle patch

Obiettivo: stimare conseguenze e patch architetturali/tecnologiche per l'astrazione di provenienza nel server Daylex.
Nessun codice modificato: richiesta di analisi e piano.
Avviato task Sinapsi e letto integralmente il documento instructions all'inizio del turno.
Verificati i punti di integrazione con get_node e letture mirate del codice.
Comando: rg -n su server per Plan, read_in_sources, invented, validate_analysis, hooks, gates, router; ha identificato i relativi file e linee.
Comando: lettura mirata di checks.py 539-570 e runstate.py 44-89,161-172; confermato che read_in_sources concatena fonti legali e consultazioni.
In checks.invented gli importi letti sono ammessi senza provenienza tipizzata: rischio di contaminazione dei fatti del caso.
Comando: lettura mirata di gates.py 264-274; confermato che il controllo citazioni legali si applica alle WRITES_TEXT.
Comando: lettura mirata di hooks.py 172-205; confermata assenza di un controllo generale di provenienza nella risposta finale.
Comando: lettura mirata di context.py 80-121,322-356; confermata separazione nel prompt FASCICOLO/FONTI VERIFICATE e regole di citazione.
Verificati anche router.sources_for, analysis.validate_analysis, admission._sources e dispatch._fixed nella ricognizione del turno.
Ricerca web su fonti primarie: RARR ACL 2023, Lost in the Middle TACL 2024, OR-Bench ICML 2025.
Conclusione: il confine semantico esiste nel prompt, ma non e' un contratto tipizzato end-to-end.
Raccomandata una pipeline di provenienza delle asserzioni: catalogazione delle evidenze, classificazione claim, verifica, correzione locale.
Raccomandata separazione dei controlli su fatti di fascicolo, autorita' giuridiche e inferenze, anche nei check numerici.
Raccomandato controllo su chat e scritture, con intervento duro solo su errori oggettivi e morbido su incertezze semantiche.
Raccomandati benchmark A/B e rilascio shadow/canary con metriche di precisione, rifiuti, naturalezza, latenza e costi.
Il git status sulla root ha restituito fatal: not a git repository; nessuna conclusione sullo stato dei sottorepository.
Aperto: implementazione non richiesta in questo turno; priorita' e criteri saranno riportati nella risposta.
Nessun test eseguito, poiche' nessun codice e' stato modificato.

<!-- sinapsi:entry 2026-11-02T00:57 -->
## 2026-11-02T00:57 — Implementate localmente quattro patch P0 di provenienza e verifica delle affermazioni; 394 test superati

Obiettivo: implementare i quattro P0 per separare fatti del fascicolo, fonti legali e inferenze, con verifica comparativa.
Nessuna distribuzione sul server GPU eseguita.
Creato RFC 012 prima di cambiare il confine interno delle evidenze e ADR 001 dopo la decisione.
Riprodotto il difetto prima della correzione: test_a_legal_amount_does_not_become_a_case_fact falliva perché 518 euro della Library era accettato come fattura.
Baseline prima delle modifiche: pytest -q escludendo il test nuovo, 382 superati.
Aggiunto provenance.py con Origin, Evidence immutabile, EvidenceSet, ID content-addressed, versione, data di vigenza quando disponibile e stato ClaimResult.
Aggiunto identifiers.py come unica definizione dei pattern condivisi tra controlli di bozza e risposta.
Convertito RunState.consulted da stringhe a evidenze tipizzate all'ingresso in dispatch.py.
Modificato read_in_sources per restituire EvidenceSet; eliminata l'accettazione di stringhe grezze nei check.
Separato Plan.evidence completo da Plan.case_evidence senza precedenti: audit legale preesistente resta compatibile.
Store.evidence ora può escludere doc numerati e filtra i documenti rimossi.
checks.invented verifica date/importi/identificativi per provenienza locale della proposizione, incluse frasi miste fatto/norma.
Il servizio validate_claims verifica riferimenti a documento/pagina, quote esatte e valori; la semantica non decidibile resta UNKNOWN.
Aggiunto gate sulle scritture e hook sulla risposta finale, riusando i budget e i percorsi di correzione già esistenti.
Le pagine citate sono lette off-event-loop e memorizzate una volta per run; le risposte senza riferimento non causano query pagina.
Test nuovi: fattura vs norma, frase mista, pagina errata, alias, precedente, data, P.IVA, articolo, quote, wire JSON, gate/hook e cache.
Comando finale: python -m pytest -q -> 394 passed, 1 warning Starlette/httpx preesistente.
Comando finale: python -m ruff check paperagent_server tests -> All checks passed.
Report riproducibile in paper_agent_server/evals/PROVENANCE_P0.md.
Verifica remota read-only: systemctl is-active paperagent-llm paperagent-api -> inactive, inactive.
Non e' stato eseguito A/B generativo live, quindi naturalezza, falsi rifiuti del modello e latenza restano non misurati.
Limite esplicito: TRACEABLE indica match di valori/riferimenti, non implicazione semantica; i gate/hook sono limitati e non garantiscono assenza assoluta di errori.
Nessun campo del protocollo desktop o storage persistito modificato.
Un successivo rilascio richiede benchmark live a modello attivo e rollout graduale, secondo RFC 012.

<!-- sinapsi:entry 2026-11-02T01:21 -->
## 2026-11-02T01:21 — Misurato P0 e la verità semantica della frase su corpus sintetico e confronto API isolato; P1 non avviata

Obiettivo: misurare falsi blocchi, qualità, token, tempi e verità semantica prima di P1.
Creati evals/semantic_gold.py (65 frasi, 14 gruppi di fonti), semantic_benchmark.py, semantic_judge.py e staged_ab.py.
Eseguito il P0 deterministico: 31/38 frasi non sostenute risultano TRACEABLE; 1/27 sostenute risulta UNSUPPORTED.
Tempo del controllo P0: p50 0,20 ms; p95 0,42 ms per frase, su CPU locale.
Eseguito Qwen3.8-27B UD-IQ3_XXS su GPU: 260 verdetti, 234 corretti (90%) rispetto alle etichette pilota.
Fonti prima della frase: 62/65 corrette; frase prima delle fonti: 55/65; 7 casi cambiano verdetto con l'ordine.
Cinque citazioni su 260 non sono letterali; tempo p50 5,04 s, p95 6,81 s; 86.536 token prompt e 17.165 output.
Audit delle etichette: perizia-5 ambigua e precedente-4 erronea; escludendole 230/252 (91,3%), stima post hoc e non indipendente.
Eseguito A/B loopback su quattro scenari reali sintetici: installato e candidato P0, stesso modello; 30/31 controlli automatici per ciascuno.
Baseline: 215,43 s, 9 passaggi, 70.218 prompt token, 4.578 output; P0: 169,49 s, 10 passaggi, 85.175 prompt token, 4.422 output.
La minore durata P0 è confusa da cache e output incompleto: la nota P0 ha una pagina vuota; baseline ha un falso positivo sul formato 3.200 € / 3.200,00 €.
Audit manuale: nota P0 tratta una bozza del perito come lavoro terminato; entrambi i pareri inferiscono clausola di recesso assente e inadempimento accertato da dati insufficienti.
Prodotto evals/SEMANTIC_P0_MEASUREMENT.md con matrice, metodo, errori e limiti; risultati grezzi in evals/out.
Verifica: python -m pytest -q => 394 passed; python -m ruff check paperagent_server tests e gli script nuovi => all checks passed.
Le API di prova ascoltavano solo 127.0.0.1:8791/8792 e sono terminate; paperagent-api e paperagent-llm sono tornati inattivi.
P1 non è stato iniziato; nessun codice di produzione è cambiato in questo turno.
La pulizia degli artefatti temporanei locali è stata respinta dal controllo automatico con motivo generico blocked by policy; sono rimasti in evals/out.

<!-- sinapsi:entry 2026-11-02T02:15 -->
## 2026-11-02T02:15 — P1 deployed with common provenance review, OCR-aware conflict attribution and observational semantic audit; 405 tests and public smoke pass

User authorized P1 and full GPU/API use; API and model were reactivated.
Recovered the five P1 items from the prior chat and opened RFC 013 before implementation.
RFC 013 is now archived ACCEPTED; ADR 002 records the implemented decision.
Added source_review.review_claims as the shared lazy page/evidence review for writes and final replies.
Centralized citation conventions and corrections for internal RAG/Library labels used as public sources.
Final chat replies now receive the same legal-citation audit already used on writes.
Added strict cross-document polarity/date/amount conflict detection and attribution reminders.
OCR discrepancies remain UNKNOWN; OCR conflicts remain advisory and are explicitly uncertain.
Statutory scenario variables no longer become hard unsupported values merely for differing from interval endpoints.
Document lookup intent avoids unrelated topical legal retrieval; case/law context remains budgeted.
Added bounded off/shadow whole-sentence audit, aggregate-only telemetry, literal-quote validation and deterministic sampling.
Shadow defaults off and is off in production; its verdicts cannot refuse or rewrite.
Added server-side stop on stray </think> after a canary duplicated a reply, and trailing empty-page normalization.
python -m pytest -q: 405 passed; Ruff on package, tests and new eval scripts: all checks passed.
Four paired P0/P1 scenarios score 31/31 each, 12 steps each; prompt tokens 101849 versus 104763.
P1 shadow candidate takes 298 s versus 233 s; audit cost is 18.4 s, with cache/generation confounds.
Initial judge evidence omitted user/open-document facts; fixed in final package, so initial verdicts are not quality scores.
Final conflict canary: 22.86 s, sourceConflicts=1, both pages cited, no chosen winner or duplicate/tag.
Final shadow canary still has one nonliteral evidence quote; final parere passes 9/9 yet retains unsupported contract assumptions.
Installed final source 849a0dae8234 using deploy/rollout-api.sh; API and LLM active, staging ports closed.
Public TLS smoke via api.daylex.it passes 5/5 in 11.7 s; /health remains loopback-only by Caddy design.
Previous package retained at /opt/paperagent/api-backups/paperagent_server.20261102T020908Z.
Report: evals/P1_IMPLEMENTATION_MEASUREMENT.md; final bundle and telemetry retained under evals/out.
Semantic intervention still requires independently adjudicated fidelity/false-block evaluation; do not claim semantic truth.

<!-- sinapsi:entry 2026-11-02T02:16 -->
## 2026-11-02T02:16 — Riconciliato il piano P0/P1 con le prove: separazione delle evidenze rilasciata, salto semantico generale non dimostrato

Richiesta: chiarire cosa è stato dedotto e implementato rispetto alla roadmap P0/P1/P2.
Riletti ADR 001, handoff e i report P0/P1 tramite memoria e filesystem autorizzati.
Comando Get-Content sui report: confermati 405 test, A/B 31/31 su entrambe le varianti,
canary di conflitto corretto e parere finale con qualificazioni non documentate.
La provenienza tipizzata risolve la contaminazione per origine; TRACEABLE non significa verità semantica.
Le cinque aree P1 sono rilasciate; il giudice semantico resta off in produzione e solo osservazionale.
Benchmark, shadow, A/B e rollback esistono, ma manca una revisione indipendente dei risultati.
Nessuna nuova modifica di codice, test o server in questo turno di chiarimento.
Non presentare 405 test o 31/31 come prova di un salto generale nella lucidità del modello.

<!-- sinapsi:entry 2026-11-02T12:55 -->
## 2026-11-02T12:55 — Published concise legal chat and clickable case-file citations with isolated source navigation, API 89d4b6566dbb and Windows build 5

The user requested a quieter legal workspace and retained the incumbent visual identity.
The task expanded to natural, clickable document references opening the cited page beside the chat.
RFCs 014 and 015 preceded the presentation and source-storage/API boundaries; ADR 003 records the decisions.
Server model text is buffered until accepted; tool preambles and rejected drafts stay private.
Both HTTP stream serializers project statuses through one shared legal-task activity catalogue.
Pings, source limitations, approvals and partial successful writes remain available.
Flutter filters technical history cards, removes duplicate progress/timers and preserves useful legal results.
Three requested design skills guided typography, hierarchy, contrast, responsive layouts and visual review.
Canonical evidence references remain unchanged in history and checks; one parser/action renders readable blue links.
Source tabs are read-only and conversation-scoped; opening a source preserves the editable document.
Actual new PDF originals share case-file limits, deletion and TTL; older records expose labelled page text.
Exact source lookup rejects ambiguous aliases, missing pages and removed documents without guessing.
Alias names now reserve future filenames, preventing an old citation from silently selecting a later upload.
Verification: python -m pytest -q -> 415 passed; Ruff clean.
Verification: flutter analyze --no-pub -> no issues; flutter test --no-pub -> 293 passed, one existing skip.
Dedicated tests cover legacy links, keyboard, panel navigation, persistence, edit target, migration and holder isolation.
Engine renders inspected for desktop, dark, narrow, large text and the open source panel.
Isolated and public API source canaries prove page 2, identical PDF bytes, authentication, caching and deletion.
The real-model presentation canary exposed and then verified a second serializer missing the projection.
Latency remains variable; buffering defers first final-answer text, while activity appears immediately.
API 89d4b6566dbb and signed Windows 0.1.0+5 published; public archive SHA256 verified in full.
Native computer use was stopped by the user's Escape and not resumed; native PDF rendering remains unverified.
Review and evidence are linked from docs/UX-chat-e-fonti-2026-11-02.txt; API and update rollback artifacts retained.
