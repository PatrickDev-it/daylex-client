# ADR 010 — Evidenze contestualizzate e benchmark paritario

Stato: accettata. Attua RFC026, primo blocco T01/T06 di RFC025.

## Decisione

Ogni area e settore ha pari peso nel proprio asse; rendicontare anche risultati minimi e copertura mancante.
Non ammettere compensazione fra settori né chiamare gold indipendente un corpus sintetico scritto dall'agente.
Distinguere verificatori strutturali, entailment, competenza giuridica e comportamento API.
Le varianti condividono la famiglia e lo split; manifest e risultati hanno hash e provenienza.
Evidence.of lega identità a sessione, originale noto, nome, origine, voce e metadati; revisione testuale SHA-256 completa.
Evidence.record esplicita gli sconosciuti: offset nel testo estratto, nessun offset PDF inventato o verdetto semantico.
Propagare i dati dal Plan esistente, senza query aggiuntive o migrazione dati.

## Motivazione e conseguenze

Riprodotte cinque regressioni prima della modifica; controlli e integrazione ora passano.
Corpus iniziale: 32 aree,16 settori,96 famiglie,960 varianti; non esaurisce le specializzazioni degli studi.
672 controlli strutturali passano;192 negativi semantici risultano tracciabili: traceable non può significare vero.
La qualificazione giuridica resta negativa senza casi specialistici revisionati e holdout indipendente.
Caucus Bench v2.3 è conservato separatamente con licenza MIT e hash: etichette esterne, nessuna validazione implicita.
La misura lessicale Library.search_articles non è una misura RAG end-to-end.
Nessun cambiamento a pesi, soglie di blocco o modello; compatibilità app beta esclusa dall'utente.
Rilascio API5a5c09213bb3:66 file identici al workspace, suite API566 passata e Ruff pulito al rilascio.
Rollback solo package: /opt/paperagent/api-backups/paperagent_server.20261104T134248Z.
