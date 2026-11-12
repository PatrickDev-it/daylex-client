# RFC 026 — Benchmark paritario multi-area e contratto minimo di evidenza

Stato: implementazione autorizzata. Completa il primo blocco T01/T06 della RFC025.

## Obiettivo e perimetro

L'utente richiede uguale priorità per tutte le materie e i settori; nessuna verticale pilota prevalente.
Ogni area ha lo stesso peso nella macro-media e una soglia separata: una buona media non compensa un'area debole.
Questa patch realizza corpus sintetico multi-area, qualificazione offline e baseline API riproducibile.
La copertura tecnica è distinta dalla competenza giuridica: niente etichetta gold indipendente per casi scritti dall'agente.
Le celle senza campioni e la validazione specialistica mancante devono risultare esplicitamente non qualificate.
Nessun addestramento, acquisto o vincolo di compatibilità con l'app beta.

## Dataset e verificatori

Un catalogo versionato governa aree, settori, scenari e provenienza. Le varianti condividono il gruppo della fonte.
Split per famiglia; hash e controlli impediscono duplicati e contaminazione tra split, senza chiamarli holdout ciechi.
Riutilizzare semantic_benchmark.measure e il client API esistenti, mantenendo una sola implementazione delle regole.
Separare corrispondenza letterale/valori/localizzatori dalla verifica semantica di negazioni, soggetti e conseguenze.
Riportare matrice label/decisione, falsi blocchi, affermazioni non supportate ammesse, unknown e denominatori.
Contare famiglie indipendenti e operatori di perturbazione, oltre alle righe: le varianti non sono nuove prove giuridiche.
Benchmark API: sorgenti sintetiche, nessun documento cliente; concorrenza controllata, timeout e output grezzo persistito.
p50/p95 e throughput sempre con numerosità, completamenti, errori e configurazione; nessuna inferenza di miglioramento senza A/B.
Il report deve fallire la qualificazione se un'area richiesta è assente o manca la validazione giuridica specialistica.

## Evidenze T06 iniziale

Evidence resta l'unico proprietario dell'identità e della serializzazione della provenienza.
L'identità distingue contesto del fascicolo, nome, origine, voce e revisione; hash completo del testo separato dall'originale.
Propagare session_id e source_ids già disponibili nel Plan alle evidenze estratte, senza nuove query o migrazioni.
Record versionato con hash originale quando noto, localizzatore, ruolo, data nota e limiti dichiarati.
Gli offset del testo estratto non sono offset del PDF originale; i campi non disponibili restano null.
Tracciabilità strutturale non equivale a entailment o validità della norma; verified non deve essere presentato come tale.
Nessuna modifica al modello o alle soglie di blocco dei claim in questa patch.

## Prove e rilascio

Prima riprodurre collisioni d'identità fra fascicoli/nomi/ruoli; poi test di propagazione e integrità dei record.
Test dataset: parità, split, hash, casi mancanti, metriche e denominatori; test che un'area mancante impedisca promozione.
Eseguire corpus sui verificatori attuali e conservare anche i fallimenti: il benchmark non si corregge per farli passare.
Suite completa, Ruff, baseline API e confronto hash live; rollback del solo package, nessuna migrazione dati.
Documentare i limiti residui e il fabbisogno di casi normativi/processuali revisionati per ogni area.

## Estensione della baseline RAG

Aggiunto Caucus Bench v2.3: 171 casi esterni, benchmark MIT distinto dal codice AGPL; hash e licenza conservati.
Etichette degli autori non revisionate internamente. Misura separata di Library.search_articles, non RAG end-to-end.
Metriche per fonte+articolo; fonti assenti nel denominatore completo, disponibilità del corpus riportata separatamente.

## Esito del primo blocco

Base tecnica implementata e rilasciata: API5a5c09213bb3,569 test passati,Ruff pulito,66 hash live corrispondenti.
960 prove/96 famiglie/32 aree/16 settori;672 controlli strutturali passano,192 negativi semantici restano traceable.
864 tentativi API: c1 273/288 conformi, c2 274/288; c4 supera il limite3/holder e produce285HTTP429.
Separati quantili delle risposte complete e dei rifiuti; primo testo API non è il primo token interno del modello.
Caucus132target: Recall@8 37.12%;108target presenti→45.37%;19target su8atti assenti,5senzaadapterUE.
Database host/copia locale identici; ablation CORE_BONUS3→0 peggiora recall,nessuna modifica al ranking live.
Qualificazione giuridica e test finale indipendente restano aperti; exit2 del gate atteso,non certificazione del modello.
Rapporto docs/BENCHMARK-MULTIAREA-RISULTATI-2026-11-04.txt;protocollo separato;artefatti verificati nel relativo bundle.
