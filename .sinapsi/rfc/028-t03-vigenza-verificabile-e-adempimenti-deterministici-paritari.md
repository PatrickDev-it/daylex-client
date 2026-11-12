# T03: vigenza verificabile e adempimenti deterministici paritari

Stato: implementazione autorizzata dall'utente; nessuna priorità di materia o settore.

## Problema ed evidenza
Library.article e router.search selezionano soltanto l'ultima copia indicizzata, senza data della richiesta.
terms.deadline sospende sempre agosto: il testo ufficiale storico L.742/1969 art.1 prevede anche 1–15 settembre.
Normattiva distingue intervallo del testo, data di osservazione e disposizione transitoria: non sono intercambiabili.
Prova grezza iniziale: docs/t03-2026-11-04/probe-ferial-2014.json.

## Confini
Aggiungere osservazioni normative immutabili nel medesimo SQLite della generazione, senza sovrascrivere lo storico.
Il resolver restituisce testo, hash, fonte, localizzatore, data richiesta, intervallo dichiarato e stato epistemico.
Intervalli della fonte inclusivi; fine aperta non autorizza previsioni oltre l'osservazione. Conflitti non arbitrati.
Snapshot/consolidato non equivale ad applicabilità al caso; deroghe e transitori restano espliciti e separati.
Richiesta storica senza copertura: unknown, mai fallback silenzioso al testo attuale.
API autenticata di risoluzione e valutazione adempimenti; strumenti agentici e RAG usano lo stesso resolver.
Acquisizioni puntuali riusano Jobs/registry/checkpoint e pipeline atomica già presenti.
Adempimenti: regola dichiarata, presupposti, soggetto, evento, eccezioni, fonte/versione/comma/quote,
documenti, responsabile, stato e prova. Input ignoto o contestato impedisce una scadenza operativa certa.
Calcolo deterministico con politica esplicita; niente inferenza di applicabilità dal solo testo della citazione.
Esito condizionale, non certificazione giuridica. Nessuna marcatura automatica adempiuto da bozza/promemoria.
Motore comune a tutte le aree; nessuna moltiplicazione di regole generiche spacciate per copertura specialistica.

## Alternative scartate
Data di acquisizione come vigenza; ultimo testo per query storiche; un intervallo unico per l'intero atto.
Calcoli liberi LLM; calendari universali; classificazione settoriale come prova dell'applicabilità.
Duplicazione del corpus corrente per ogni data e modifiche distruttive dell'indice pubblicato.

## Verificatori
Prima/dopo modifica articolo, confini temporali, abrogazione, conflitto, lacuna, data futura e ambigua.
Date documento/deposito/notifica distinte; eccezione e transitorio ignoti; bozza non esecuzione.
Benchmark tecnico con uguale numero e peso per 32 aree e 16 settori; gold giuridico separato e non qualificato.
Suite completa, Ruff, regressione retrieval precedente, smoke API autenticato, snapshot e rollback conservati.
Rapporto con hash e risultati; nessuna misura sintetica presentata come copertura di tutte le norme.

## Esito verificato
Rilasciato runtime a57bf0bf35a4; indice03e7ae31…fe1b0c preservato dopo correzione finale del verificatore.
651test passati,58nuovi;Ruff pulito;1200controlli comuni su32aree16settori,anche host.
Acquisizione23osservazioni/17testi/11articoli/8atti;storico parziale,nessun gold professionale qualificato.
Regressione recupero132query: graduatorie eRecall45.4545% invariati.
384HTTP200 perendpoint deterministici;401senzaauth;publish/runidempotenti;73hash sorgenti corrispondenti.
Smokefinale2/2done:periodoferiale storico corretto e lacuna1900 dichiarata senza testo corrente.
Lo smoke iniziale aveva esposto il fallback nel verificatore:corretto source_review/provenance e aggiunto test negativo.
Conservate quote complete durante splitfrasi:un punto interno non disattiva più la verifica letterale.
Calcolo positivo resta condizionale:regole dichiarate,comma/entailment/ricevuta non certificati.
API e corpus ripristinabili ai backupT02;modello,pesi,training eapp invariati.
Rapporto docs/IMPLEMENTAZIONE-T03-2026-11-04.txt;bundle conSHA e verify_bundle.py.
