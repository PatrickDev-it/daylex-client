# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (189 lines, ~4160 tokens) to archive/session-0006.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0006.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-02T20:33 -->
## 2026-11-02T20:33 — Produzione con OCR isolato, copertura per pagina, 4×32768 e Windows b8; Gemma270M escluso dopo fallimento qualitativo

Implementati i tre interventi autorizzati in RFC023; ADR006 accettata e compressa sotto budget.
Originali runtime tutti i formati per sessione/SHA; qualità per pagina, omissioni e completezza esplicita.
Tool copertura_fascicolo distingue estrazione da unità con passaggi forniti nel turno; metadati esclusi dalle evidenze.
Lettura con offset per pagine lunghe; retry OCR fallito mantiene SHA/numero e ricostruisce FTS senza duplicati.
Ingestion limitata2thread/8posti,429 su saturazione e capacità trattenuta fino alla fine del thread cancellato.
OCR in unità separata,Unixsocket privato,2worker/coda12,200%CPU/2GiB,affinità8,9,20,21.
Eventi UI sintetici reali; tool generico non implica scrittura; history resta separata.
PDF misura contenuto e rifiuta overflow; test prima fallito sul vecchio ClipRect, poi superato per tutti i layout.
Sei pagine PDF renderizzate e ispezionate; intestazioni/footer a larghezza vincolata.
Confrontati8/4slot,stessi pesi/131072token:8richieste sintetiche14.259s vs11.309s,nonSLA.
Quattro prompt21624token tutti200 in89–92s,picco13686MiB; attivati4×32768.
Gemma270M Q8 CPU62casi noti:6label esatte,23false ammissioni,mediana0.606s; candidato disattivato,intento resta27B.
APIpubblica OCR198caratteri/score95.46/0.39s; tre utentiIstanza17.56/18.85/19.58s,zeroerrori/scritture,linkSHA.
Smoke finale dopo hotfix6.60s,sessione cancellata,nessun dato corpus modificato.
python -m pytest -q:510passed;8testnuovi ripetuti dopo ultima modifica,ruffclean.
flutter test:304passed/1skip;flutter analyzeNoissues;Windowsreleaseb8 da checkout pulito89.6s.
Pubblicato Windowsb8 firmato,MacZIP158file1121172byte; codice build comparato senza differenze.
verify_production.py:12/12,61file identici,source553ec1b143d8,capacità eOCR aggiunti alla verifica.
Rapporto docs/RAPPORTO-OCR-CAPACITA-2026-11-02.txt,copia0600 nel corpus; aggiornatiRFC023/RFC022.
Limiti: code non persistenti,legacy ignoto,modello piccolo non qualificato,nessuna garanzia semantica o SLA.

<!-- sinapsi:entry 2026-11-02T21:20 -->
## 2026-11-02T21:20 — Fascicoli estesi: identità SHA, copertura e upload limitati in produzione b9; benchmark 102 file/2852 pagine

Verificata la checklist e valutate le fonti pubbliche indicate dall'utente; RFC024 e ADR007.
Correzioni: identità dei byte, DOCX strutturato/sezioni, PDF5000p e OCR oltre200 con budget/qualità/riesame.
App: file locali letti durante upload, due slot globali, cancellazione coda, rilascio byte con identità separata.
Controlli recuperano pagine citate; analisi seleziona materiale prima di caricarlo; ledger intervalli SHA e gate di copertura.
Gate circoscritto a dichiarazioni esplicite sull'intero fascicolo, evitando blocchi per singole pagine.
Corpus ufficiale Corte costituzionale CC BY-SA3.0:100pronunce1848p reimpaginate più1001p e3scan sintetiche.
Baseline 2651/2852p,5/8marcatori; candidato2852/2852p,8/8,82.91MiB,6.754s.
OCR separato201p:200→201marcatori,CER57/11457→0/11457,~26.5s; solo scansioni sintetiche pulite.
ExportFlutter1001p:1001marcatori recuperati,1.14MB,0.642s,picco processo~460MiB; resta in memoria.
python -m pytest -q:520passed; ruff clean; flutter test307passed/1skip; analyzerNoissues.
9DOCXprivati leggibili come sezioni; nessuna migrazione varianti richiesta nei16DB live.
BuildWindowsb9 riuscita, sorgenti confrontati zero differenze; Maczip sorgenti aggiornato.
Rolloutmirato source8f4976748bc9/65file; verify_production.py12/12,config invariata,API/LLM/OCRattivi.
SmokeIstanza viaAPI10.526s,zeroerrori/scritture,linkSHAunitsection,sessione test eliminata.
Risposta distingue istanza da provvedimento; 'presentata in data' resta una formulazione da non equiparare al deposito.
Rapporto completo docs/RAPPORTO-FASCICOLI-ESTESI-2026-11-02.txt.
Nessun training o giudiceLLM attivato; RFC024 parziale: Word reale,OCRdegradato,queuepersistente,semantica/SLO/exportstreaming aperti.

<!-- sinapsi:entry 2026-11-03T10:00 -->
## 2026-11-03T10:00 — Ricognizione RFC aperte: grammatica RFC018 non implementata; output 27B e Gemma senza nuovo training

Richiesta di stato delle RFC e grammatica italiana degli atti; utente chiarisce27B anziché7B.
Letti catalogo,istruzioni,RFC001–012/016/018–024 e ADR001/002 tramiteSinapsi.
Verificati sorgenti language.not_italian e ExportService: filtro lingua/renderer non sono correzione grammaticale.
Ricerca runtime/dependency non trova motore grammaticale; RFC018 resta proposta come autorizzato originariamente.
SSHhealth conferma8f4976748bc9,27B/4×32768,intentIsolatedfalse; candidatoGemmainactive.
Archivio storicoMacb1 ancora presente; differenziati lavori aperti e intestazioni obsolete012/006.
Nessun training/giudice/nuovosoftwareattivato; nessuna nuova prova di qualità grammaticale dichiarata.
Scritto docs/STATO-RFC-QUALITA-ITALIANO-2026-11-03.txt con10RFC sostanzialmenteaperte,residui009,piano018 e limiti.
Non avviati test applicativi perché ricognizione read-only; prove consistono in letture codice e interrogazioni runtime.

<!-- sinapsi:entry 2026-11-04T10:45 -->
## 2026-11-04T10:45 — Attivati controllo linguistico per revisione ed export PDF verificato: API 4b7971f2e76d, app b11 e ZIP Mac allineati; copertura italiana ancora parziale.

L'utente autorizza controlli alla creazione, ad ogni modifica e prima dell'export, superando il precedente vincolo sola RFC018.
Installato LanguageTool6.6 privato con Java21,CPU200%,RAM1GiB,nessun egress esterno.
Aggiunto document_review.py e POST /v1/documents/review autenticato; hash,UTF16,rilievi e verifica PDF condivisi.
Server verifica il documento risultante dalle scritture; client verifica testo prima del rendering e PDF effettivo.
Il commit del workspace avvia la verifica anche prima del successivo frameUI; test falliva senza hook,ora passa.
Export fallisce se controllo incompleto,PDF difettoso,versione cambiata o rilievi rilevanti non risolti.
Conferma manuale circoscritta al passo e alla revisione; nessuna sostituzione automatica.
Il benchmark ha smentito un blocco grammaticale indiscriminato: falso positivo a seguito,Salerno e numerosi latinismi.
Diagnostica12frasi:3/7errori rilevati,0/5falsi blocchi dopo protezioni; non è accuracy rappresentativa.
9DOCX privati:394passaggi,428rilievi preliminari,25.35s; originali inalterati,nessun dato a cloud.
PDF4layout ispezionati e verificati; controlli testo/punteggiatura/pagine/glyph/regioni invisibili; etichette copertina italiane.
python -m pytest -q:528passed;Ruff pulito.
flutter test --no-pub:313passed+1skip;flutter analyze:no issues.
Smoke reale:creazione bozza5.9s,HTTP200,zeroerrori;check grammaticale/PDF ed endpoint pubblico riusciti.
Windowsb10 pubblicato poi superato da b11 per hook ad ogni commit; build finali da staging isolato,parità sorgenti verificata.
Windowsb11 firmato61897474byte;Macb11 sorgenti161file1128668byte;nessuna compilazioneApple.
verify_production.py:13/13,66file identici,source4b7971f2e76d;4slot×32768 e intent27B invariati.
ADR008 accettata,RFC018 parziale; rapporto docs/RAPPORTO-GRAMMATICA-EXPORT-2026-11-04.txt.
Residui:copertura grammaticale,lessico giuridico,benchmark indipendente e chat; nessuna promessa di italiano perfetto.

<!-- sinapsi:entry 2026-11-04T12:16 -->
## 2026-11-04T12:16 — Analisi e RFC025 per Qwen27B sui flussi documentali: RAG multivigente, fonti e dataset qualificati, SFT/DPO/RL e roadmap misurabile

Richiesta: analisi approfondita della specializzazione agentica27B e miglioramento RAG sui flussi di ricerca documentale.
Svolto solo planning; nessuna modifica applicativa o del servizio.
Letti workflow Sinapsi, handoff, RFC003/004/005/020/021/022/024 e pratiche pertinenti.
Pack grafo deboli/parziali confermati sul codice autorevole, esclusi duplicati evals/out.
Config27B IQ3_XXS,4slot32768,KVq4_0; runtime non riesaminato live.
SQL read-only sul backup legal.sqlite:111atti,18512articoli,5099pronunce,0gap.
Archivio locale costruito1novembre; conteggi non descrivono tutte le leggi o produzione odierna.
Identificati FTS/BM25, schema senza multivigenza completa e libreria Cassazione assente.
Riletti metadata/README delle fonti GitHub recuperate;7commit conservati.
BetterCallClaude Italia tutorial raggiunto all'URL corretto;template memoria fascicolo,licenza nonindividuata.
JSON mcp-legal-it:100record,10categorie,tier27/25/34/14;nessuna validazione legale integrale.
Fonti primarie Normattiva,Corte,CELLAR/EUR-Lex e card dataset consultate.
Separati diritti codice,dati,training,redistribuzione;nessun downloadmassivo.
Confrontate RAG,SFT,LoRA/QLoRA,DPO,RLVR,DAPT,distillazione,quantizzazione,QAT e pruning.
Creato rapporto TXT con15sezioni,43link,12ticket,stime esplicitamente ipotetiche e gate.
Allocata e scritta RFC025PROPOSED;nessuna ADR o decisione runtime alterata.
Creati JSON evidenze e verifica con SHA del rapporto.
Comando Python via stdin:PASS su sezioni,43riferimenti,7commit,100template e conteggiSQLite.
Prima regex di controllo includeva elenco reward:corretta a titoli maiuscoli e verifica ripetutaPASS.
Aperto rapporto nel pannello;restano da eseguire tutti gli esperimenti e interventi proposti.

<!-- sinapsi:entry 2026-11-04T12:44 -->
## 2026-11-04T12:44 — Audit integrale backend Qwen/RAG: 100 file, nove controesempi e priorità RFC025 riviste

Richiesto nuovo esame approfondito del codice relativo al piano, senza implementare. Usati Sinapsi start/read instructions/practices/graph_stats/query_graph/get_node/get_neighbors, poi sorgenti reali per relazioni Python non risolte e Dart assente; esclusi snapshot evals/out. Letti integralmente 66 file backend (14701 righe), 19 client/bridge (3865), 8 deploy (258), 7 eval/scripts (943):100 file/19767 righe. Creati rapporto docs/AUDIT-QWEN-RAG-CODICE-2026-11-04.txt e cartella audit-qwen-rag-2026-11-04 con ledger SHA/range, coverage, mappa847simboli, prove e verifica. Suite locale python -m pytest -q:528passed/1warning/7.66s. Nove probe sintetici riproducono: bypass controlli risposta length, omissione system nel budget strutturato, matrice query-dependent con cache query-independent, perdita pagina in conversione doc.N, falso health FTS senza postings, strategia card con importo inventato, parser evidenza incompatibile con header voce, ricomparsa upload dopo delete durante estrazione, negazione aggiunta accettata da quote_found. Verifica primaria Corte194/2018 e150/2020 contraddice automatismi prescritti da playbook lavoro. Conservate distinzioni: controesempi non frequenze live; traceable non verità; protezioni client revisione/idempotenza/export già presenti. RFC025 aggiornata: Fase0 prima di RAG/training; piano precedente rimanda alla revisione. inventory.py e verify_audit.py PASS,100hash sorgenti invariati; nessun modello/GPU/Flutter/live/deploy/training/spesa o modifica applicativa. Alcune letture tronche ripetute; errori preliminari probe e path/quoting risolti; risultati finali riproducibili.

<!-- sinapsi:entry 2026-11-04T13:17 -->
## 2026-11-04T13:17 — Priorità API Fase0 rilasciate: 549 test, 20 regressioni corrette, cache tokenizer 25→1 RPC e rollout verificato

Implementate C01–C10 di RFC025 in 15 moduli backend: citazioni letterali senza fuzzy/negazioni; conservazione pagina prima del rendering; controlli length/partial; validazione cifre/date dei campi analisi; cache matrice legata al quesito/payload/modello; voce separata; budget strutturato comune; lease revocabili per upload; FTS integrity-check. Corretto anche falso blocco live saldo1000-200=800 come inferenza aritmetica. Inventario18playbook/41righe materiali, revisione giuridica completa ancora aperta. Utente esclude compatibilità app beta e prioritizza performance API. Prove:549passed/1warning in5.86s; Ruff package+tests pulito;21nuovi test,20fallivano sul backup. Benchmarkhost25conteggi identici→1RPC,4209token invariati,mediana warm6.96→0.0117ms; non benchmarkend-to-end. Smoke live saldo/negazione riusciti. Deploy0ef64338baee,66file identici,servizihealth/idleverificati. Primo rollout conumask077 caricava vecchiosite-packages: corretto permessi e script confingerprintatteso; secondorolloutesercitato. Rapporto docs/IMPLEMENTAZIONE-API-FASE0-2026-11-04.txt,artefatti docs/phase0-qwen-rag-2026-11-04/. ADR009accettata, RFC025compressa entrobudget. Nessun cambio pesi, training, acquisto o aggiornamento app.

<!-- sinapsi:entry 2026-11-04T13:26 -->
## 2026-11-04T13:26 — Chiarita la sequenza post-Fase0: baseline e verificatori prima di fonti, RAG, strumenti e training

Richiesta: indicare le fasi naturali successive al piano corretto dopo audit e rilascio.
Letti instructions, RFC025 e handoff attraverso Sinapsi.
Confrontata la sezione9 del rapporto di audit con i limiti del rapporto di implementazione.
Nessuna nuova ispezione del runtime o attestazione di prestazioni.
Nessuna modifica al codice, ai pesi o alla configurazione.
Prodotta sintesi docs/FASI-SUCCESSIVE-API-DOPO-AUDIT-2026-11-04.txt.
Il primo blocco è T01 e il contratto minimo delle evidenze T06.
Include scelta della verticale pilota, baseline, controlli positivi e negativi dei verificatori.
Separati regressioni note e test indipendenti per la valutazione finale.
Richieste metriche di qualità, falsi blocchi, p95, carico e costo per task valido.
T02/T04 danno registro fonti e acquisizione persistente con provenienza.
T03 introduce versioni temporali e adempimenti deterministici.
T06 completa la tracciabilità fonte/versione/localizzatore/claim.
T05 confronta recupero ibrido e rerank con la baseline.
T07 porta template e strumenti a risultati verificabili.
T08/T09 rimangono esperimenti su SFT e instradamento dopo diagnosi dei deficit residui.
T10/T11 subordinati a reward qualificati e vantaggi misurati.
T12 e profilazione API accompagnano tutte le fasi.
Ribaditi i limiti: test tecnici non certificano correttezza giuridica; soglie RFC proposte.
La materia pilota non è stata scelta implicitamente; nessuna stima di calendario nuova.
Mantenuto il vincolo utente: API prioritarie, nessuna compatibilità app beta richiesta.
