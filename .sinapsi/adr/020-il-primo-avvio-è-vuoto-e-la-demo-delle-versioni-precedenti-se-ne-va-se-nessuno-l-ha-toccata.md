# ADR 020 — Il primo avvio è vuoto, e la demo delle versioni precedenti se ne va se nessuno l'ha toccata

Da `docs/adr/ADR-0002-primo-avvio.md` (2026-10-26), spostato qui il 2026-11-19 (rfc/048). Ambito: `src/client/app`.

## Status
accepted (2026-10-26)

## Context
Il primo avvio scriveva una demo (progetti "Acme Corp" e "Internal", documenti, chat): l'avvocato trovava lavoro di
altri. Sulle installazioni distribuite la demo c'è già, a volte mescolata a lavoro vero.

## Decision
- Il primo avvio crea un solo progetto vuoto, "Generale"/"General" (`first_run.dart`); la demo vive solo nei test
  (`test/demo_fixture.dart`).
- La vecchia demo si riconosce dagli id fissi (`legacy_demo.dart`), mai riusati. `withoutUntouchedDemo` toglie solo ciò
  che nessuno ha toccato: resta una chat scritta o rinominata, un documento modificato o usato da una chat che resta,
  un progetto rinominato o non vuoto.
- Un solo proprietario per file: i documenti li cancella il workspace (`WorkspaceRepository`), le chat solo
  `ChatArchive.deleteDroppedDemo`, e solo per gli id della demo.
- Il recupero non tocca nulla: da `.bak` o dai file sparsi si tiene tutto, demo compresa.

Scartate: cancellare tutta la demo (perde il lavoro fatto dentro), lasciarla, un marcatore di cartella pulita (la
regola è idempotente), cancellare le chat orfane (servono al recupero).

## Consequences
- Un'installazione nuova parte vuota; una aggiornata perde la demo non toccata e tiene il resto.
- I test dichiarano i dati di partenza (`demoOverrides`, `seedDemoChat`); un test di guardia lega gli id della
  fixture a quelli riconosciuti sul disco.
- Da fare (P2): le versioni orfane in `snapshots/` della demo, con la pulizia di adr/019.
