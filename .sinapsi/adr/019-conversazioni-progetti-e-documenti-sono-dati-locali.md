# ADR 019 — Conversazioni, progetti e documenti sono dati locali

Da `docs/adr/ADR-0001-dati-locali.md` (2026-10-05), spostato qui il 2026-11-19 (rfc/048). Ambito: `src/client/app`.

## Status
accepted (2026-10-05)

## Context
L'app teneva tutto in memoria: a ogni riavvio ripartiva dalla demo e le chat nuove sparivano.

## Decision
Ciò che l'avvocato crea è un dato locale, fonte di verità: progetti, chat, messaggi, documenti, versioni citate,
turni della Review, chat attiva. Il server non conserva conversazioni: riceve lo storico a ogni richiesta e tiene solo
il fascicolo (testo estratto, cancellato dopo 30 giorni senza uso).
- Dove: `%APPDATA%\PaperAgent\data`, `~/Library/Application Support/PaperAgent/data`, `~/.local/share/paperagent/data`;
  `PAPERAGENT_DATA` lo sostituisce.
- Un JSON per entità con `version`: `workspace.json`, `documents/`, `chats/`, `snapshots/` (scritti una volta),
  `preferences.json`. Scrittura atomica, 300 ms dopo l'ultima modifica e alla chiusura. Un JSON non valido va da parte
  (`.corrupt-<ms>`); un file bloccato non si tocca e l'app smette di scrivere fino al riavvio.
- Non si salvano: annulla/ripeti, log dell'agente, ciò che è in corso, approvazioni in attesa (riaperte rifiutate).

Scartate: conversazioni sul server (dati fuori dallo studio, niente lavoro offline), `shared_preferences`.
Rimandato: SQLite (drift), per la ricerca su tutte le chat o oltre ~1.000 chat.

## Consequences
- Un riavvio non perde nulla; una chat ripresa ritrova il suo fascicolo (l'id non cambia).
- La protezione dipende dal disco (BitLocker, FileVault) e dal backup dello studio.
- Nei test (`FLUTTER_TEST`) l'archivio è spento (adr/020).
- Da fare al 2026-10-05, non riverificato: P0 originali degli allegati in locale, per ricaricare un fascicolo scaduto;
  P1 cifratura a riposo (DPAPI/Keychain); P1 esporta/importa un progetto; P2 pulizia di `snapshots/` orfani.
