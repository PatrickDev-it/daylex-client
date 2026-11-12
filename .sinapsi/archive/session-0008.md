# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (145 lines, ~4444 tokens) to archive/session-0007.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0007.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-04T14:07 -->
## 2026-11-04T14:07 — Benchmark paritario operativo: 960 prove, 864 richieste API e baseline RAG; evidenze contestualizzate rilasciate

Utente autorizza T01/T06 e precisa: nessuna verticale prevalente, pari importanza per tutte le materie e settori.
Sinapsi start/instructions/practices e query/get_node usati; relazioni Python spesso assenti, verificati sorgenti reali.
RFC026 prima del confine Evidence; ADR010 dopo decisione e rilascio.
Creati registro32aree/16settori,96famiglie sintetiche,960varianti e split per famiglia visibili, non blind.
Riutilizzati semantic_benchmark.measure e client/harness; manifest/hash, controlli parità, contaminazione e copertura.
Evidence.of distingue sessione,originale,nome,voce,origine e metadati; SHA256testo completo e record versionato.
Propagazione in admission,dispatch,runstate,source_review senza query nuove o migrazioni; span PDF ignoto resta null.
Prima modifica:5regressioni falliscono; dopo6test contratto/integration passano.
python -m pytest -q:569passed/1warning; Ruff package+tests+eval nuovi pulito; target eval successivi passati.
Offline:672/672 strutturali,0falsi blocchi;192/192 negativi semantici traceable,non entailment.
--require-qualified exit2 atteso: qualificazione giuridica falsa; corpus legacy65mostra31negativi tracciabili/38.
Rilascio API5a5c09213bb3;66SHA corrispondenti,health idle verificato dopo tutte le misure.
Baseline864richieste:288percarico1/2/4; c1 273conformi,14formato,1label; c2 274conformi,14formato.
p95 complete c1 2.48s,c2 5.98s;throughput~39/min entrambi,nessun guadagno dimostrato.
c4 supera Capacity3/holder:285HTTP429,solo3complete; rifiuti separati dai quantili successo.
Modello GGUF10.93GB SHA effettivo c0b7c303... verificato; sampling0.7/top_p0.8/top_k20;nessun seed.
60campioni risorse nel solo c2:GPU13690MiB,API RSS447100kB,LLM4134196kB massimi osservati.
Importato Caucus Bench2.3/171casi conMIT,gitblob/SHA identico; etichette esterne non revisionate internamente.
Library.search_articles su132target:Recall@8 37.12%,MRR0.2594;n108targetpresenti→45.37%.
19target riferiti a8atti assenti,5UEsenzaadapter;39casi senza target esclusi;non RAG end-to-end.
Stessi risultati eSHAcorpus host/locale;ablation CORE_BONUS3→0 peggiora37.12→35.61%,non cambiato live.
Smoketest operativo saldo/negazione2/2;notata possibile sovrainterpretazione deontica,non certificata dal controllo.
Rapporto140righe,protocollo paritario,37artefatti conhash e verify_bundle.py:engineeringchecks true,legalqualification false.
Aggiornata roadmap eliminando verticale pilota;nessun training,costo,app change o acquisto.
Restano gold specialistici indipendenti,T02fonti,T03temporalità/adempimenti,T06span,T05hybrid e verificatori qualificati.

<!-- sinapsi:entry 2026-11-04T14:54 -->
## 2026-11-04T14:54 — T02/T04 rilasciati: registro fonti, acquisizione persistente, 593 test e Recall@8 37,12→45,45%

Implementato il perimetro acquisizione normativa di T02/T04, con RFC027 e ADR011.
Utente mantiene priorità API, nessuna compatibilità app beta e parità fra materie/settori.
Registry unico per endpoint, attribuzione, diritti separati, quote ignote e temporalità.
Riprodotto verify che accettava source=random-blog; ora fonte sconosciuta rifiutata anche da Library.
Jobs SQLite WAL/FULL, lock OS, checkpoint immutabili e recovery; retry persistente con Retry-After.
Export Normattiva interi: richiestaExport=V, verifica atto/data effettivi; il parametro iniziale restituiva originale.
CELLAR ufficiale: metadati/versioni e testo italiano Formex/XHTML; acquisiti GDPR,AIAct,NIS2.
Corretti num_key/suffissi/decimali e testo operativo AKN dentro heading; nessuna generazione dei testi normativi.
Generazioni indice/manifest atomiche; staging incompleto rifiutato; incremento conserva atti precedenti.
Rollback conserva originali e generazioni; pubblicazione ripetuta sul server changed=false.
24 test dedicati includono processo os._exit(23),ripresa,concorrenza,corruzione,rollback e incremento.
python -m pytest -q:593passed/1warning preesistente; Ruff package/tests/retrieval pulito.
Corpus111→122atti,18512→21064articoli,5099pronunce invariati;11jobready.
Caucus132query/gold invariati:Recall37.1212→45.4545%,MRR.259361→.289286,nDCG.286873→.329321.
Macro47categorie37.6486→46.7621%;11casi migliorano,0peggiorano;72zero-recall restano.
Disponibilità storica108 corretta106:2undecies/2quaterdecies collassavano su2;nuovo132/132.
Host/locale stessoSHA e graduatorie;host search p50/p956.69/17.43ms,non carico API/RAGend-to-end.
RolloutAPIa4f880c472bb,70file identici,health/lookup6ok;prima preparazione fermata su protezione file/tmp,senza cambioAPI.
Rapporto docs/IMPLEMENTAZIONE-T02-T04-2026-11-04.txt;47artefatti hash,verify_bundle engineeringtrue/legalfalse.
Nessun modello/training/app/timer;T03/T05/T06 aperti,queue privata e bootstraplegacy fuori dal perimetro persistente.

<!-- sinapsi:entry 2026-11-04T15:35 -->
## 2026-11-04T15:35 — T03 rilasciato: resolver temporale, adempimenti condizionali, 651 test e 1200 controlli paritari; corretto anche il verificatore finale

Implementata T03 su richiesta: vigenza e adempimenti con pari priorità fra aree e settori.
Letti stato/istruzioni via Sinapsi; grafo spesso senza relazioni, verificati i call site effettivi.
RFC028 prima dei confini; ADR012 riassume la decisione finale, compressa sotto budget.
Riprodotti query storica che restituiva testo2026 e calendario2014 che produceva10ottobre anziché27ottobre.
Aggiunte osservazioni immutabili, intervalli della fonte, hash, timestamp e resolver senza fallback corrente.
Acquisizione puntuale riusa Jobs; controlla atto/articolo/allegato e disambigua pubblicazione GU.
Piano23jobready,17testi distinti,11articoli,8atti; nessuna pretesa di multivigenza universale.
RAG, cerca_fonti e schede delle norme propagano la data richiesta; date ambigue non diventano attuali.
API autenticate resolve/obligations-evaluate/schema, senza chiamata LLM nel calcolo.
Adempimenti dichiarati/versionati: fatti ignoti o contestati e quote/hash errati bloccano la scadenza.
Successo calculated_conditional; comma ed entailment non certificati; ricevuta dichiarata non prova esecuzione.
Calendario centralizzato: sospensione fino15settembre prima2015, agosto dal2015, festività4ottobre dal2026.
Termine giudiziale diverso/date discordanti disattivano default40giorni; calcoli condizionali non vincolano i gate.
Primo smoke ha esposto un ulteriore fallback corrente nel verificatore finale e una risposta di lacuna bloccata.
Corretto source_review/provenance, mantenendo SQLite fuori dall'event loop; nuovo test negativo sul testo storico.
Conservate quote intere nello splitfrasi: un punto interno non può disattivare il controllo letterale.
python -m pytest -q:651passed/1warning preesistente;58nuovi test. Ruff pulito.
Benchmark locale/host:1200controlli comuni,25per32aree16settori,stesso peso; gold specialistici qualificati0.
Caucus132query conserva tutte le graduatorie,Recall45.4545%,MRR.289286,nDCG.329321;72zero-recall.
API finale a57bf0bf35a4,73hash corrispondenti; indice03e7ae31…fe1b0c e corpus corrente invariati.
384richieste HTTP deterministiche200;401senzaauth;run/publish ripetuti idempotenti.
Ultimo p95loopback c4:resolver3.92ms/adempimenti4.45ms,misura breve suhost condiviso,non SLO/benchmarkGPU.
Smoke finali2/2done:feriale storico corretto15.82s,lacuna1900 dichiarata2.87s;health finaleidle.
Rapporto docs/IMPLEMENTAZIONE-T03-2026-11-04.txt;42artefatti hash,verify_bundle engineeringtrue/legalfalse.
RollbackT02 conservato; nessun training/modello/app modificato. Storico completo,regole/gold specialistici,T05/T06/T07 aperti.

<!-- sinapsi:entry 2026-11-04T16:50 -->
## 2026-11-04T16:50 — Consolidamento tecnico T03/T06/T05 rilasciato: recupero CPU, citazioni risolvibili, 694 test; qualificazione e target RAG ancora aperti

Utente autorizza conclusione T03/T06/T05, pari priorità a tutte le aree; usare corpus disponibili, revisione professionale successiva.
Sinapsi instructions/practices/query/get_node usati; codice reale prevale su grafo parziale/stale; RFC029 prima dei nuovi confini, ADR013 dopo.
Implementati RetrievalProvider comune, BM25 neutrale/dense/RRF/rerank, scope/versione/score/degrado espliciti.
Runtime ONNX CPU locale con E5small e mMarcoMiniLM ufficiali, revisioni/licenze/SHA fissati, venv separato e limiti risorse.
ACL/rimozioni/filtri temporali prima di ranking/cache; cache privata solo RAM, nessuna inference esterna.
Build41.583chunk interrotta da duplicati intra-batch: riprodotto, deduplicato, ripresa da checkpoint; log fallito conservato.
Indice pubblicato immutabile con writerlock; build ripetuto unchanged=true e quattro SHA invariati.
Evidence v2 distingue frammento/pagina/articolo; EvidencePack/CitationSpan e resolver comuni a norme/fascicoli/adempimenti.
Audit claim→fonti/citazioni emesso prima di done, conservato dal client; rendering non altera numeri/negazioni verificati.
Corretto shadow semantic_audit: quote inventata prima entailed1, dopo0; resta off e non qualificato.
Smoketest storico iniziale fallito: data «vigente al» scambiata per dato operativo; probe prima/dopo e otto test dimostrano causa/correzione.
Date di versione validate da grammatica condivisa; date discordanti, scadenze senza fonte e quote inventate restano bloccate.
EXPLAIN ha mostrato SCAN articoli; lookup ora indicizzato,500lookup5670→28,82ms;132ranking dense invariati.
Ablation Caucus132query/47categorie: Recall@8 baseline45,45%,dense70,45%,RRF65,91%,rerank72,73%.
Dense scelto per MRR/nDCG/Recall@20 e latenza;37migliorano,4regrediscono,91pari; deficit pubblicati, nessuna criticità legale inventata.
Recall@20 dense83,33% contro target95%: target non raggiunto; conformance non equivale a qualificazione.
python -m pytest -q:694passed/1warning; Ruff package/tests/nuovi eval/installer:All checks passed.
Conformance locale/host1776/1776,37controlli per32aree/16settori,96famiglie sintetiche; gold professionali0.
DeployAPI f772a08e4056,79SHA uguali a workspace e worker; API/env precedenti conservati, rollback archive verificato col backup.
288HTTP200/0degradi; ricerca p95loopback52,58/90,09ms c1/c4;7route401 e3ulteriori401 sul dominio pubblico.
Smoketest finale4/4done conID risolvibili: storico,lacuna,ricerca normativa,allegato sintetico con negazione; output iniziale conservato.
Fallback su porta chiusa dimostrato senza fermare il worker; health finale idle e servizi attivi.
Corpus invariato122atti/21064articoli/5099pronunce/23osservazioni; Qwen/GPU/app/training invariati.
Rapporto CONSOLIDAMENTO-T03-T06-T05-2026-11-04.txt;66artefatti hash e verify_bundle.py engineeringtrue/legalfalse/qualitycompletefalse.
ADR e note nuove compresse ai budget; restano copertura storica, qualificazione semantica/professionale e target recupero, T07 separato.

<!-- sinapsi:entry 2026-11-04T17:33 -->
## 2026-11-04T17:33 — Interfaccia progressiva e italiana rilasciata: Windows13, APIc02071dfa9b5,327testFlutter/697Python e prova reale prima della risposta finale

Utente richiede grafica allineata alle API, avanzamento granulare per conversazione e interfaccia interamente italiana.
Sinapsi start/instructions/practices/query/get_node; Dart fuori indice verificato sui sorgenti. Skill Impeccable applicata.
RFC030 prima dei confini; ADR014 dopo decisione. Backup285file prima modifica, senza git.
Riprodotto trasporto che cancellava dettagli e rendeva quiet ogni fase; due regressioni fallivano prima della correzione.
public_event espone solo etichette/conteggi operativi ammessi; scrittura ogni50parole, istruzioni interne nascoste.
TurnProgress mantiene una scheda per turno, isolata per conversazione; tempo osservato e cronologia espandibile.
Ricevute e confronti delle pagine sono visibili dopo ogni modifica, prima della risposta finale.
Errore/arresto chiudono testo e stato; riavvio di ricevuta incompleta mostra esito da verificare, non mancata applicazione presunta.
HttpAgentClient interpreta evidence; scheda fonti con passaggi/voce/versione distingue tracciabilità e qualificazione giuridica.
Centralizzati nomi di componenti/fasi/eventi/impaginazioni; dettagli tecnici copiabili separati dalle etichette.
Italiano forzato anche con vecchie preferenze inglesi; tradotti modelli iniziali, duplicati, errori e menuMac53titoli.
Istruzioni al modello adottano terminologia italiana senza riscrivere citazioni originali; verifica reale senza layout/premium/callout.
flutter test:327passati/1liveescluso; python -m pytest -q:697passati/1warningStarlette; analyze e Ruff puliti.
Test dedicati: progressione prima di done, due conversazioni, errori, cancellazione, ripristino e fonti mancanti.
Rendering Flutter desktop/scuro/390px/testo200% ispezionato; nessun overflow. Detector[] non assunto come certificazione Dart.
Prova reale su memoria sintetica: stato locale13ms, prima modifica10.266s, confronto10.268s, seconda13.218s,fine14.360s.
Campione commerciale precedente respinto dal filtro, conservato; nessun allentamento della politica per far passare il collaudo.
APIc02071dfa9b5 rilasciata,79hash corrispondenti; salute finaleidle. Modello/corpus/worker/env invariati.
Windows0.1.0+13 compilata, firmata, pubblicata e verificata via manifesto pubblico;61.865.428byte.
Versione12intermedia superata dalla13 per il caso di ripristino; sorgentiMacb13 pronti, nessuna compilazione nativaMac.
Rapporto INTERFACCIA-PROGRESSIVA-ITALIANA-2026-11-04.txt;51file,45artefatti hash,verify_bundle engineeringtrue/legalfalse.
BackupAPIprepatch171655Z(f772),manifestoWindows11 e sorgenti originali conservati; rollback non eseguito.
Restano la validazione Mac nativa e le priorità legali/RAG già documentate, non certificate da questa modifica UI.
