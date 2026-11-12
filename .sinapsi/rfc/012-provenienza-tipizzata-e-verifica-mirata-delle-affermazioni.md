# RFC 012 — Provenienza tipizzata e verifica mirata delle affermazioni

> Status: **ACCEPTED (local implementation; live evaluation pending)** · Classification: **LTS REQUIRED**

## Release criterion

Un fatto del fascicolo non usa cifre, date o identificativi presenti solo nella Library
o in un precedente di altro processo. Una proposizione normativa può usare la Library.
Risposta finale e scritture attraversano lo stesso controllo; il protocollo desktop resta invariato.

## Context

Il prompt distingue FASCICOLO e FONTI VERIFICATE, ma `read_in_sources` univa
`plan.sources` e tutte le consultazioni. `checks.invented` ammetteva importi di legge
anche in una bozza che li attribuiva al caso. Il gate normativo copriva le scritture;
la chat finale non aveva un controllo generale di provenienza.
`analysis.validate_analysis` offre già un precedente per il confronto puntuale con pagine e Library.

## Proposal

1. Un contratto interno immutabile distingue REQUEST, OPEN_DOCUMENT, CASE_DOCUMENT,
   LEGAL_AUTHORITY, PRECEDENT, INFERENCE e UNKNOWN. Un'evidenza porta ID stabile,
   testo letto, eventuale documento/pagina, riservatezza e stato di verifica.
2. `Plan` mantiene i campi testuali del prompt; `RunState` registra le consultazioni
   col tipo assegnato dallo strumento chiamato. I controlli ricevono `EvidenceSet`,
   non una concatenazione indistinta.
3. Un servizio unico divide scritture e risposta finale in proposizioni. Per i riferimenti
   espliciti verifica documento, pagina, citazione testuale e valori esatti. Per le norme
   controlla la Library. Il risultato TRACEABLE non certifica l'implicazione semantica.
4. Gli importi di un fatto del caso richiedono evidenza del caso. Gli importi normativi
   richiedono evidenza giuridica. Errori oggettivi attivano gate o follow-up limitati.
5. Nessun campo obbligatorio del client e nessun testo sensibile nei log.
   Prima del rilascio live servono benchmark del modello e analisi dei falsi rifiuti.

## Alternatives

- Solo prompt: lascia la provenienza fusa nei controlli server.
- Citazione obbligatoria per ogni frase: irrigidisce le risposte senza provarne la correttezza.
- Giudice LLM su ogni frase: aggiunge costo, latenza e variabilità ai confronti esatti.
- Fine tuning immediato: non ripara la perdita di provenienza nel server.

## Decision

Assegnare l'origine al confine di ingresso e verificare deterministicamente ciò che è
controllabile. Il RAG è un meccanismo interno; la fonte primaria recuperata resta citabile.
Le parafrasi semantiche non sono dichiarate verificate per il solo match di valori.

## Consequences

Nessuna migrazione dei client. Le pagine citate sono caricate una volta per run, fuori
dall'event loop. Le parafrasi complesse restano UNKNOWN; serviranno benchmark e una
successiva estensione mirata. Falsifica la scelta un test A/B con più falsi blocchi
o minore utilità senza una riduzione della contaminazione fattuale.
Rollback: disattivare gate e hook di provenienza, senza conversioni di dati persistiti.
