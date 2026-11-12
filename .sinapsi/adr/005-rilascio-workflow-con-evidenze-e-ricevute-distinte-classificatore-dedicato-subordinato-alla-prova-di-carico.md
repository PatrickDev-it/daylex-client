# ADR 005 — Workflow verificabile e classificatore subordinato al carico

## Status
Accepted per le correzioni distribuite il 2 novembre 2026. Attuazione parziale di RFC019.

## Context
Le riparazioni spostavano la risposta dall’incarico al controllo; negazioni e metadati editor diventavano false evidenze.
La classificazione usa il 27B principale. Il candidato CPU9B passa alcuni controlli di qualità ma scade sotto carico.

## Decision
Mantenere la richiesta corrente durante la riparazione, sostituire candidati obsoleti e ricontrollare gli invarianti.
Separare lettura e scrittura; lo stato draft dell’editor non appartiene alle evidenze del fascicolo.
Riferimenti canonici con SHA e risoluzione nella sessione autenticata; titoli abbreviati non sono identità.
Client: ricevute per turno e controllo del documento atteso prima di applicare una modifica.
Code finite prima dell’ammissione, costi del preflight misurati e warm-up di un solo prefisso nello scheduler.
Predisporre scheduler dedicato ma non distribuire i candidati che falliscono qualità o deadline; nessun fallback nascosto.
Conservare originali immutati e valutazioni separate, escluse dal training automatico finché non revisionate (RFC021).

## Consequences
API3fd9c34728d3 e Windows0.1.0+7 distribuiti;502 test Python,303 Flutter e10 controlli produzione passati.
Smoke pubblico dopo riavvio API6,98s; modello già caldo. Non è uno SLO.
Ciarlo risponde nuovamente al contenuto, ma rimangono errori semantici;tre fascicoli concorrenti:6/21timeout a240s.
Il9B non è attivato:6/6timeout a25s con contesti reali concorrenti. Produzione resta27B;RFC022 governa il candidato futuro.
Nessuna certificazione di verità semantica, né exactly-once dopo crash. Grammatica e giudice semantico restano inattivi.
Rollback pacchetto/config salvati in api-backups con suffisso20261102T190510Z; hotfix warm-up precedente190923Z.
Dettagli e limiti: docs/RAPPORTO-WORKFLOW-DATASET-2026-11-02.txt.
