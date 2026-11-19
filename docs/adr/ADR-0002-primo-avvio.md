# ADR-0002 · Il primo avvio è vuoto, e la demo delle versioni precedenti se ne va se nessuno l'ha toccata

- **Stato:** accettato
- **Data:** 2026-10-26
- **Ambito:** app desktop (`app/` di daylex-client), cartella dei dati locali (ADR-0001)

## Contesto

Fino a oggi, al primo avvio, l'app scriveva sul disco una demo: i progetti "Acme Corp" e "Internal", due documenti e tre chat già avviate. Chi apriva l'app trovava lavoro di qualcun altro. Inoltre un documento della demo poteva finire allegato a una chat nuova, cosa segnalata dai beta tester.

L'app deve mostrare solo il lavoro dell'avvocato. Sui dischi delle installazioni già distribuite, però, la demo esiste già, a volte mescolata a lavoro vero. Togliere il codice della demo non basta, e cancellare quei dati alla cieca distruggerebbe lavoro.

## Decisione

**Un primo avvio crea un solo progetto vuoto**, "Generale" in italiano e "General" in inglese (`firstRunWorkspace`, `lib/features/workspace/first_run.dart`). Non ci sono chat, documenti o messaggi. La demo esiste solo nei test (`test/demo_fixture.dart`).

**La demo che una versione precedente ha salvato viene riconosciuta dagli id fissi** che aveva (`lib/features/workspace/legacy_demo.dart`). Quegli id non si riusano mai. All'avvio, `withoutUntouchedDemo` toglie solo la parte che nessuno ha toccato:

| Elemento della demo | Resta se |
|---|---|
| Chat | qualcuno ci ha scritto (`updatedAt` dopo `createdAt`) oppure l'ha rinominata |
| Documento | è stato modificato (`metadata.updatedAt` dopo `createdAt`) oppure lo usa una chat che resta |
| Progetto | è stato rinominato oppure contiene ancora una chat o un documento |

Il lavoro dell'avvocato resta sempre, compreso quello salvato nei progetti della demo. Se della demo non resta nulla e non c'è altro lavoro, l'app parte come un primo avvio.

**Ogni file ha un solo proprietario.** I documenti tolti li cancella il salvataggio successivo del workspace (`WorkspaceRepository`). I file delle chat tolte li cancella solo l'archivio delle chat, con `ChatArchive.deleteDroppedDemo`, all'avvio delle chat. La cancellazione riguarda solo gli id della demo: una chat senza indice può essere lavoro che il recupero deve riportare.

**Il recupero non tocca nulla.** Se `workspace.json` è danneggiato, l'app ricostruisce il workspace da `.bak` o dai file sparsi e tiene tutto, demo compresa: senza l'indice non si distingue una chat della demo su cui si è lavorato. Una cartella di dati scritta da una versione più recente resta in sola lettura e non viene pulita (ADR-0001).

## Alternative considerate

- **Cancellare tutta la demo a ogni avvio.** Scartata: perde il lavoro fatto dentro i progetti e le chat della demo, che i beta tester hanno usato.
- **Lasciare la demo dov'è.** Scartata: è proprio ciò che l'avvocato non deve vedere, e resterebbe per sempre sulle installazioni già distribuite.
- **Una migrazione che segna la cartella come "pulita" e non ci torna più.** Scartata per ora: la regola è idempotente e costa una scansione del workspace già in memoria, quindi un marcatore aggiungerebbe stato senza beneficio.
- **Cancellare le chat orfane in generale.** Scartata: sono proprio i file con cui il recupero ricostruisce un indice perso.

## Conseguenze

- Un'installazione nuova parte vuota. Un'installazione aggiornata perde la demo non toccata, senza chiedere nulla all'avvocato, e tiene tutto il resto.
- I test che hanno bisogno di dati di partenza li dichiarano con `demoOverrides` e `seedDemoChat` (`test/demo_fixture.dart`). Un test di guardia verifica che gli id e i nomi della fixture siano quelli che l'app riconosce sul disco.
- Il test di architettura "ogni file sul disco ha un solo proprietario" resta valido: il repository del workspace non cancella file di chat.

## Da fare

| # | Punto | Priorità |
|---|---|---|
| 1 | **Versioni orfane** in `snapshots/` lasciate dalle chat della demo cancellate: le copre la pulizia generale prevista da ADR-0001, punto 5. | P2 |
