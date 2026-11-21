# ADR 021 — Conversazioni, progetti e documenti sono dati locali, nelle cartelle Daylex

Sostituisce adr/019: stessa decisione, cartelle e variabile rinominate da rfc/054. Ambito: `src/client/app`.

## Status
accepted (2026-11-21; vale dal primo rilascio di rfc/054, prima vale adr/019)

## Context
Il nome PaperAgent lascia l'app, anche dalle cartelle dati (rfc/054).

## Decision
Ciò che l'avvocato crea è un dato locale, fonte di verità: progetti, chat, messaggi, documenti, versioni citate,
turni della Review, chat attiva. Il server riceve lo storico a ogni richiesta e tiene solo il fascicolo (testo
estratto, cancellato dopo 30 giorni senza uso).
- Dove (`currentAppDataDir`): `%APPDATA%\Daylex\data`, `~/Library/Application Support/Daylex/data`,
  `~/.local/share/it.daylex.desktop/data` (l'id dell'app, come Flutter su Linux); `DAYLEX_DATA` la sostituisce.
  La cartella PaperAgent di una versione ≤ b2901 vi è spostata all'avvio; finché non si può, si lavora in quella.
- Un JSON per entità con `version`: `workspace.json`, `documents/`, `chats/`, `snapshots/` (scritti una volta),
  `preferences.json`. Scrittura atomica, 300 ms dopo l'ultima modifica e alla chiusura. Un JSON non valido va da parte
  (`.corrupt-<ms>`); un file bloccato non si tocca e l'app smette di scrivere fino al riavvio.
- Non si salvano: annulla/ripeti, log dell'agente, ciò che è in corso, approvazioni in attesa (riaperte rifiutate).

Scartate: conversazioni sul server; `shared_preferences`; su Linux `~/.local/share/daylex`, che contiene l'app
installata ed esisterebbe sempre, così lo spostamento non avverrebbe mai. Rimandato: SQLite.

## Consequences
- Un riavvio o un aggiornamento da ≤ b2901 non perde nulla (VM Windows e Linux, rfc/054).
- Protezione: disco cifrato e backup dello studio; nei test l'archivio è spento (adr/020). Aperti da adr/019.
