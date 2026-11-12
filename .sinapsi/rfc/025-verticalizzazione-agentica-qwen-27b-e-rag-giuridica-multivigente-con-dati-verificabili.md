# RFC 025 — Verticalizzazione agentica Qwen 27B e RAG giuridica multivigente
> Stato: IN PROGRESS — correzioni tecniche Fase 0 rilasciate; revisione legale e fasi successive aperte.
> Approfondimento: docs/PIANO-QWEN-27B-RAG-LEGALE-2026-11-04.txt.
> Evidenze: docs/ANALISI-QWEN-RAG-2026-11-04.evidenze.json.

## Obiettivo
Aumentare compiti legali corretti per costo e tempo, riducendo la revisione professionale.
Non esiste una misura utile di tutti i neuroni dedicati al diritto: preservare lingua, numeri e ragionamento generale.
Ordine proposto: fonti/RAG → strumenti/template → SFT → DPO → RL verificabile → compressione ulteriore.
Il rapporto contiene inventario fonti, tecniche alternative, ricette, metriche, costi e backlog T01–T12.
Questa RFC coordina005/020/021/022/024; non modifica ADR accettate né riapre RFC004 senza evidenza nuova.

## Baseline e fonti
Inventario e fonti primarie con commit/URL: rapporto ed evidenze JSON indicati sopra.
Runtime: Qwen3.8-27B UD-IQ3_XXS, RTX5060Ti16GB, quattro slot32768, KVq4_0, contesto131072.
Corpus baseline:111atti,18512articoli,5099pronunce,0gap; nessuna copertura universale o multivigenza completa.
Recupero corrente FTS5/BM25; embedding e rerank da qualificare. Cassazione esclusa dal catalogo corrente.
Gemma270M non promosso; intento sul27B. Nessun nuovo training o acquisto autorizzato dal planning.

## Confini e responsabilità
Un SourceRegistry possiede origini, endpoint, quote, diritti, copertura e aggiornamenti.
Un CitationResolver risolve ID/versione/localizzatore al testo originale e distingue verifiche strutturali/semantiche.
Un contratto RetrievalProvider serve libreria e fascicoli; indici privati rimangono segregati per tenant/pratica.
TemplateRegistry estende playbook esistenti; regole e riferimenti non duplicati nei prompt.
DatasetBuilder possiede provenienza, gruppi, split, annotazioni, licenze e report; non gli originali privati.
L'esecutore possiede permessi/side effects; modello e documenti recuperati non possono autorizzare azioni.
Priorità utente: performance e correttezza delle API; compatibilità con l'app beta NON richiesta.
Le migrazioni conservano gli originali e consentono rollback.

## Fonti e riuso
P0: Normattiva nazionale con AKN multivigente, EUR-Lex/CELLAR italiano, Corte costituzionale.
Normattiva API documenta O/V/M; ampliare l'inventario non equivale a garantire tutto il diritto italiano.
Gazzetta per pubblicazione/rettifiche; fonti regionali federate e locali con connettori/perimetri propri.
Cassazione/merito: qualificare accesso e termini; scraper di terzi non supera il vincolo del catalogo corrente.
OpenGA esaminato è metadati; non dichiararlo automaticamente corpus di sentenze integrali.
Garante/autorità/tributario/CURIA/HUDOC sono backlog di connettori da qualificare secondo le pratiche.
Per ogni fonte distinguere consultazione, indicizzazione, training, redistribuzione e dati personali.
Magistra e BetterCallClaude plugin AGPL: riferimenti; incorporazione subordinata alla compatibilità del riuso.
LexCausa README CC BY-NC-ND: ricerca concettuale, nessuna incorporazione commerciale presunta.
mcp-legal-it Apache2: candidato strumenti/template; audit separato dei dati e servizi chiamati.
Tutorial BetterCallClaude: cinque template di memoria fascicolo; licenza non individuata, non importare i testi.
ITA-Bench: codice Apache2, dataset con licenze proprie; awesome datasets è un catalogo di collegamenti.
dossier-legal: card CC BY4, copertura dichiarata non contata; riconciliare licenze originarie e metadati.
Nessun download indiscriminato di formulari commerciali o invio privato a teacher cloud.

## RAG temporale e verificabile
Raw immutabile → parsing staging → controlli → delta → indicizzazione → manifest atomico.
Queue persistente, checkpoint, idempotenza, rate limit, retry limitati;403/429 non significano documento assente.
Work/expression/manifestation, URN/ELI/CELEX, articolo/comma, versioni, date validità/applicabilità/conoscenza.
Date ignote restano ignote; fetched_at non è vigenza. Regimi transitori richiedono valutazione esplicita.
Chunk per struttura normativa; sezioni fatto/motivazione/dispositivo nei precedenti; originali privati con SHA/localizzatori.
Lookup esatto + BM25 + embedding, RRF e rerank; confrontare Qwen3Embedding0.6B/BGE-M3 e rerankerCPU.
Punto iniziale40+40candidati, rerank20–40,8–16passi finali; calibrare su gold e budget, non valori accettati a priori.
ACL prima del ranking e nelle cache; nessuna ricerca cross-tenant poi filtrata alla fine.
Espansione grafo iniziale su citazioni/modifiche esplicite, un salto; relazioni inferite con evidenza e stato.
Pacchetto evidenze con ID, ruolo, versione, localizzatore, estratto, copertura e limiti.
Verificare identità, corrispondenza del testo e supporto della singola affermazione come tre livelli distinti.
Assenza nell'indice, indisponibilità e mancanza di versione verificata sono esiti diversi.
Workflow esaustivo persistente per fascicoli lunghi; consegna pagine non prova comprensione.
Preservare citazioni decisive, prefisso/lista strumenti stabile RFC003A; masking integrale RFC004 resta respinto.
Adempimenti: presupposto, soggetto, evento iniziale, regola, eccezioni, scadenza, fonte/versione e ricevuta.
Calcoli deterministici versionati; data atto/deposito/notifica non intercambiabili.

## Training e compressione
Gold sviluppo300–500scenari; pilotSFT5000esempi poi20–50k solo se la curva giustifica il costo.
Mix candidato35%tool,25%grounding,15%sintesi,15%recovery/astensione,10%replay; controllare anche per token.
Dati candidati: ITA-CASEHOLD, MultiEURLEX-IT, ToolACE, xLAM; test e licenze sempre separati.
Documenti privati restano RFC021;9originali non sono9coppie gold né un benchmark indipendente.
Split per famiglia/documento/procedimento/origine; parafrasi nello stesso gruppo; holdout e calibrazione separati.
QLoRA sul checkpoint canonico compatibile, non sul GGUF IQ3; NF4/BF16 se supportato, r16/r32, pilot4–8K.
Target moduli dell'ibrido estratti dal modello; loss assistant/tool e maschere verificate sul template reale.
Mini-adapter round-trip prima del run completo; qualificare --lora oppure mergeBF16 e nuova quantizzazione.
DPO dopo SFT con2–5kcoppie sostanziali; evitare preferenze basate sulla sola fluidità/lunghezza.
RLVR/GRPO solo sandbox con tools versionati e validator indipendenti; nessun RL online sui clienti.
Reward: vincoli critici prima del successo, qualità prima dell'efficienza; azione reale verificata, non autodichiarazione.
Test reward hacking: rifiuto totale, citazioni decorative, omissione, manipolazione artifact, parser exploit.
JudgeLLM non è verità giuridica; calibrazione e revisione umana, misure di disaccordo.
DAPT solo dopo deficit dimostrato con evidenze gold; replay e recupero SFT per contenere forgetting.
Imatrix legale+mista prima di QAT/pruning; quantizzare dall'alta precisione, non requantizzareIQ3 per recuperare qualità.
Pruning strutturato5/10% solo ricerca con recovery e runtime; sparsità non implica speedup senza kernel.
Specialista intento segue RFC022; Gemma270M non promosso. Distillazione27B→piccolo è confronto, non promessa.
Speculative/MTP e thinking adattivo richiedono test compatibilità/memoria/p95; nessun cambio runtime implicito.
Esclusi ora: tokenizer surgery, merging indiscriminato, MoE upcycling, abliteration come falsa specializzazione.

## Risorse ed economia
16GB produzione non è un laboratorio libero per27Btraining lungo; non competere con servizio/trainer condiviso.
48–80GB dedicati sono candidati per QLoRA, da profilare100step; RL può richiedere altra strategia/memoria.
Zero spesa permane finché non autorizzata una capacità a pagamento; il planning non avvia acquisti.
Preventivo da token/throughput misurato, ore×tariffa e revisione umana; dati gratuiti non rendono gratuito training.
ROI da minuti netti di revisione risparmiati, frequenza pratiche e costo totale; nessuna cifra commerciale inventata.

## Valutazione e gate proposti
Confronti: corrente; RAG candidata a pesi fissi; evidenze gold con modello corrente; gold con modello adattato.
Separare quantizzazione, retrieval, prompt e sampling con ablation; più tecniche insieme non danno diagnosi.
Proposta1200queryRAG,400taskagentici,100documenti con revisione esperta; stressOCR/carico/crash separato.
Zero bypass/cross-tenant/fonti inventate nei casi critici; lookup esatti/versionati100% sul set qualificato.
Recall@20≥95%, nessuna materia<90%; supporto claim materiali≥98%; successo task≥90% e confronto baseline.
Target riduzione25%tempo revisione; p95 pesi non oltre+10% salvo beneficio motivato; VRAMmargine≥8%,target10%.
Metriche per classe, denominatori, astensioni e bootstrap per famiglia; nessun successo solo sui task completati.
Zero errori non è rischiozero: per bound95%≤1% servono299casi indipendenti nel denominatore pertinente.
Gate intento RFC022 separato; regressioni italiane/generali e test tecnici pertinenti restano obbligatori.
Holdout congelato prima del tuning; dopo ispezione diventa regressione e serve nuova prova indipendente.

## Sequenza e stato
Settimana1 baseline;2–3fonti/versioni;3–5retrieval/template;5–7SFT;7–9DPO/quant;9–12pilot/RL opzionale.
Backlog nel rapporto:T01baseline,T02fonti,T03versioni,T04jobs,T05retrieval,T06evidenze,T07template,
T08SFT,T09intento,T10DPO/RL,T11compressione,T12release. Ogni ticket ha owner e prova di accettazione.
Bundle immutabile modello/tokenizer/template/runtime/policy/corpus/indice/report; shadow,canary,rollback.
Revisione GDPR/ruoli/diritti e classificazione AIAct per destinazione d'uso; non certificazione in questa RFC.
Completato qui: audit documentale, conteggi, ricerca primaria, piano e registro evidenze.
Gli esperimenti sui pesi e le fasi T01–T12 restano aperti; nessuna nuova qualità del modello attestata.

## Audit integrale backend e revisione delle priorità — 2026-11-04
Rapporto: docs/AUDIT-QWEN-RAG-CODICE-2026-11-04.txt; dettagli riproducibili in docs/audit-qwen-rag-2026-11-04/.
Letti tutti66file Python backend/14701righe;19client/3865righe;8deploy/258righe;7eval-script/943righe.
Totale100file/19767righe; hash invariati; mappa847simboli. Non audit di ogni widget/dipendenza/repo esterna.
Sinapsi orientamento/query/identità/neighbors; relazioni Python spesso STRUCTURE absent; call site verificati nei sorgenti.
Suite locale528passed/1warning/7.66s; nove controesempi offline riprodotti; nessun test Qwen/GPU/live/deploy.
P01 length pubblica importo non supportato e done; P02 conteggio strutturato ignora system effettivo.
P03 cache matrice non distingue query; P04 rendering(doc.N) perde pagina prima della verifica.
P05 verifica FTS external-content passa anche senza postings; P06 strategia card conserva importo inventato.
P07 header con voce perde parsing evidenza; P08 delete durante estrazione consente riapparizione documento.
P09 quote_found accetta negazione aggiunta; quoted_span la respinge. Non tutti i percorsi usano il matcher permissivo.
Rilievo legale C01: playbooks.py237–246 impone automatismi art3/art4 d.lgs23/2015 colpiti da Corte194/2018 e150/2020.
Fonti verificate: https://www.cortecostituzionale.it/scheda-pronuncia/2018/194 e /2020/150.
I probe PASS confermano limiti osservati: invertirne aspettative quando corretti; non frequenze di errore in produzione.
Nuova precedenza: Fase0 contratti/finalizzazione/cache/job/indici e revisione playbook → RAG → template → SFT → DPO/RL.
Non usare traceable/done/citazioni fuzzy come reward di verità legale; qualificare validator prima di training.
I controlli di provenienza e sugli effetti restano server-side; nessun vincolo di compatibilità client.
RAG: resolver temporale distinto dall'applicabilità; source span tipizzati prima del rendering; fetch completo selettivo.
Diagnosi proposta: modello corrente con evidenze gold e pipeline corrente con generatore gold, prima di cambiare pesi.
Record training distingue candidato grezzo, trasformato, eseguito, payload post-budget, fonti/versioni e artefatto.
L'audit era in sola lettura; la successiva implementazione è registrata sotto.
La sequenza nel rapporto di audit prevale sulla precedente scansione settimanale, da ricalibrare dopo Fase0.

### Implementazione Fase 0 autorizzata — 2026-11-04
- Citazioni: confronto letterale a token normalizzati; recupero OCR separato, restituisce il testo originale.
- Verifica scritture sulla versione con pagina; produzione doc. N solo per la presentazione.
- Risposte length: stessi vincoli di provenienza/importi; esito partial quando il testo troncato supera i controlli.
- Analisi: controlli su tutti i campi narrativi; nessuna data derivata per sola vicinanza cronologica.
- Matrice: identità della cache include richiesta, coordinate, prompt/schema e modello configurato; vecchie chiavi invalidate.
- Fonti: intestazioni di consultazione normalizzate al confine verso Evidence; voce separata dal localizzatore.
- Budget: contare messaggi effettivi, schemi effettivi e riserva output; preflight comune alle generazioni strutturate.
- Ingestione: lease persistente per upload; delete invalida il lease e il commit non ricrea un fascicolo cancellato.
- FTS: integrity-check con confronto al contenuto esterno in transazione annullata, oltre ai conteggi.
- Playbook lavoro: rimuovere gli automatismi superati; imporre verifica del regime e delle fonti applicabili.
- Prove e backup SHA: docs/phase0-qwen-rag-2026-11-04/.
- Suite:549passed,1warning; Ruff pulito.21nuovi casi:20fallivano sul backup precedente.
- Live:source0ef64338baee,66file identici; smoke saldo/negazione riusciti. ADR009 e rapporto IMPLEMENTAZIONE-API-FASE0.
- Cache tokenizer:25→1RPC,4209token invariati; dettagli e limiti nel benchmark.
- Inventario18guide/41righe materiali; revisione giuridica completa per regimi temporali ancora aperta.
