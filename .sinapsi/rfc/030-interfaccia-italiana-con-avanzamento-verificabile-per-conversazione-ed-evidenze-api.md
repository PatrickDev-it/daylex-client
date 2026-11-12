# RFC 030 — Interfaccia italiana e avanzamento verificabile

Stato: implementazione autorizzata dall'utente il 2026-11-04.

## Problema misurabile
protocol.public_event elimina i dettagli e QUIET_STEPS include ogni stato salvo degraded.
ConversationPresentation nasconde progress/tool_call/matrix e workflowDetail, compresi i confronti delle modifiche.
AgentController non costruisce più la cronologia di avanzamento; HttpAgentClient ignora il nuovo evento evidence.
UI italiana contiene ancora chat/log/layout/offline, codici operazioni e selettore inglese.

## Decisione
Progressione per conversazione: avvio immediato, stato corrente, dettagli operativi, tempo trascorso e cronologia aggiornati.
Solo eventi eseguiti/osservati: nessuna catena di pensiero, percentuale inventata o successo dedotto dalla sola attesa.
Backend mantiene sanitizzazione dei dettagli interni; espone etichette operative e conteggi di lettura/redazione già misurati.
Battiti di connessione aggiornano la presenza senza creare passaggi duplicati né sovrascrivere dettagli utili.
Operazioni documentali e confronti prima/dopo visibili dopo applicazione effettiva; argomenti tecnici esclusi dalla conversazione.
Conclusione, errore e interruzione distinti; nessuna spunta di riuscita per un turno interrotto; stato isolato per conversazione.
Evento evidence interpretato e conservato: fonti/passaggi/voce/versione, riscontro strutturale distinto da validazione giuridica.
Interfaccia italiana deterministica, incluse preferenze precedentemente inglesi; localizzazione centralizzata negli ARB.
Nomi propri, contenuto originale dei documenti e identificatori tecnici copiabili non sono tradotti arbitrariamente.
Identità visuale esistente preservata: app operativa, progressione compatta espandibile, tema chiaro/scuro, testo ingrandito.

## Verificatori
Riproduzione prima/dopo: stato e modifica visibili prima di done, parole/letture progressive non cancellate dal trasporto.
Test cancellazione/errore/disconnessione, duplicati, due conversazioni concorrenti e ripristino da archivio.
Evidenze sconosciute/non risolvibili non diventano confermate; quote in sola lettura e collegamenti nel proprio fascicolo.
Controllo stringhe italiane/etichette enum/errori, rendering desktop/stretto/scuro/testo200%, nessun overflow.
Suite Flutter e Python, schema/generatore Dart allineati; smoke API reale e build desktop riproducibile.
Backup sorgenti prima modifica in docs/ui-progressiva-2026-11-04/source-before.zip; rilascio con rollback.

## Esito
Attuata con ADR014. Windows0.1.0+13 firmata e pubblicata; APIc02071dfa9b5 attiva,79file identici.
327testFlutter/697Python e prova reale di modifica con eventi prima della conclusione; analisi statica/Ruff puliti.
554etichette censite e53titoli macOS tradotti; i testi originali e i dati tecnici copiabili restano fedeli alle fonti.
Ripristino: ricevuta senza esito marcata interrupted/«Esito da verificare», non rifiuto presunto.
Rapporto docs/INTERFACCIA-PROGRESSIVA-ITALIANA-2026-11-04.txt; evidenze, backup, diff e manifest in docs/ui-progressiva-2026-11-04.
macOS: sorgenti allineati e menuXML verificato, nessun binario nativo compilato o pubblicato da Windows.
