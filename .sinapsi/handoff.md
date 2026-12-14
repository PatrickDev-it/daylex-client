# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

**Module shelf (2026-12-10).** La libreria Windows è in `C:\@modules`; la repo principale usa tre junction e il
worktree `hybrid-reply` quattro.

## Stato (14-12, ora italiana)
- PRODUZIONE invariata: server c79edbb9277d (Daylex 235b182, rfc/116) dalle 00:47 del 13-12, agent_providers 0.6.0,
  client v0.1.0-b5201 (daylex-client main f19fb2c).
- master locale ha due commit NON spinti e NON rilasciati: dc7cd25 (server, rfc/117) e 1ba51ef (src/client, rfc/117 e i
  16 punti dello scan). Spingere solo con OK: `git push daylex-client master` (non esiste `origin`).
- Albero controllato 4ae7c0ca67d2: server 1930 passati e 19 saltati; moduli 49+48+392; gen_dart corrente; tripwire 0.
  Flutter locale: 859 passati, 8 saltati, 1 fallito (server_trust_test vuole openssl, che manca su Windows).
- Non committati e dell'owner: AGENTS.md, .sinapsi/summary.md, .sinapsi/project-map.md. Da committare con la memoria:
  .sinapsi/rfc/117-…, handoff, session, lessons (come «sinapsi: memory of …»).
- Ritorno del codice in produzione: /opt/daylex/api-backups/daylex_server.20261212T234725Z (fbc05ef481af, rfc/115),
  oppure lo snapshot `dicembre-rilascio`.
- Shelf: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.
- rfc/113-115 in archive/rfc-0016, rfc/116 in archive/rfc-0017; rfc/117 live, stato BUILT.

## rfc/117 come funziona
- Server: `agent/feeds.py`. Una corsa avviata con `X-Run-Resume: 1` vive in un feed che sopravvive alla connessione.
  - La risposta porta `X-Run-Id`.
  - `GET /v1/agent/runs/{sid}/events?run=&after=n` rende le righe dopo la n-esima, poi quelle vive.
  - Un feed che nessuno legge si ferma dopo `RESUME_GRACE_S` = 120 s.
  - `POST .../stop {"run"}` ferma la corsa; è idempotente (`{"stopped": false}`).
  - Una nuova corsa sulla stessa sessione ferma la precedente.
  - Senza l'header non cambia nulla.
- Client: `http_agent_client.dart`.
  - `_post(resumable:)` imposta l'header prima del corpo.
  - Conta le righe complete. Su un errore di trasporto riprova a 1, 2, 4, 8 e poi ogni 15 s (`resumeRetryDelay`),
    finché dura la grazia, e ogni tentativo ha un timeout.
  - Una riga illeggibile si richiede una volta dallo stesso indice.
  - `onCancel` manda Stop: per lo Stop dell'utente e anche dopo una corsa finita in errore.
- Chat: `ChatLog` (chat_log.dart) e `Transcript`.
  - Due sliver attorno a un centro: storia sopra, nuovi sotto.
  - Il segui-fondo è una fisica di scroll (transcript_scroll.dart).
  - Il pacchetto flutter_gen_ai_chat_ui resta solo per `ChatMessage` e `ChatUser`.
  - `CardExpansion` e `_ProgressCardState` restano vive (keep-alive) quando l'utente ne ha cambiato lo stato.
- Export:
  - `PdfExportController.export(ask:)`: con `ask` la posizione si sceglie prima; senza, va in `downloadsDir()` con
    `freePath`, e la finestra compare solo se Download non esiste.
  - Revisione per versione (`documentReviewProvider(doc)`), riprovata una volta.
  - `ExportStopped(ExportStop.busy/unreviewed)`.
  - `DocLanguage` (doc_language.dart) è l'unica fonte di lingua, carta, separatore CSV e BOM.
  - `fileStem` mette uno spazio al posto dei caratteri che il file system rifiuta.
- Versioni: `SnapshotStore.idOf` = docId@updatedAt. `restore()` rimette la versione con il suo `updatedAt`, quindi
  dopo un annulla annullato l'id si ripete e il riepilogo mostra di nuovo Annulla.

## rfc/116 (agent/scheduler.py), in breve
- Il server sceglie lo slot di ogni generazione del 9B e lo manda (`id_slot`). llama-server `--parallel 4
  --no-kv-unified` decodifica insieme solo slot consecutivi: 61 tok/s da sola, 58 in due vicine, 29 in due lontane.
- `Scheduler._place`: meno code con chi genera, poi lo slot che tiene il prompt (`_wrote`), mai la casa di un'altra
  conversazione degli ultimi `HOME_S` = 300 s, poi vicino a quelle case, poi lo slot fermo da più tempo.
- `_set_aside` manda in RAM (`--cache-ram 8192`) il prompt di uno slot lasciato: 0,65 s invece di 5,3 s.
- llama-server commit 15fcfc7, sorgente in /opt/daylex/src/llama.cpp-15fcfc7357f8.

## Il resto di rfc/115
- Claude chiama leggi / scrivi_documento / modifica_documento con `ricetta` e `obiettivo`. `agent/recipes.py` ha 34
  ricette; `leggi_insieme` fa 2-3 letture indipendenti.
- `legal/terms.py` scrive le scadenze; `terms.counted_ends` e `provenance.validate_claims` rifiutano un termine contato
  male.

## Il banco (evals/task_bench.py)
- 17 turni sintetici, Claude e 9B veri, solo sul trainer; `--users N`. Usa il llama-server di produzione: prima
  controllare `/slots` e le unità `daylex-planner@`.
- Ultimi numeri: due utenti 49-52 tok/s (prima 38); un utente 57,9 tok/s. I casi falliti cambiano a ogni giro.

## Manutenzione
- ATTIVA, con 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Si chiude solo con OK esplicito.

## Fragile / da sapere
- scripts/test.sh del rilascio ora esegue anche test/document_export (8 file). Su macOS e Linux non hanno mai girato
  in CI: al primo rilascio guardare quei test.
- I golden test/goldens/readiness/workspace-* sono rigenerati su Windows: il composer è cambiato.
- La telemetria dei tempi di una corsa ripresa copre solo la prima connessione.
- I test sotto fake async con I/O vero avviano l'I/O dentro `tester.runAsync`.
- `BEFORE_SWITCH` (test_short_analysis.py, test_norms_card_lines.py) fissa l'impronta del prompt d'analisi.
- Un conto scritto dal server il 9B lo legge come un fatto: non calcolarne uno che la richiesta non chiede.
- `check.snapshot` su Windows non porta il bit eseguibile: `git diff --raw <albero>:src/server HEAD:src/server`.
- Gli heredoc con backslash si rompono: in Bash, script con Write/Edit; in PowerShell il messaggio di commit va da
  file (`git commit -F`). git su `.sinapsi` va lanciato dalla radice.
- rollout-api.sh cambia solo daylex_server. Se cambia pyproject.toml: `uv pip install --no-deps /opt/daylex/api`.
- daylex-ocr e daylex-ocr-model si fermano e ripartono con daylex-api. API_PORT 8787.
- Le righe 168-170 di `lessons` sono in italiano e lunghe: il file è in inglese a 120 colonne.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` con SHA256SUMS, in una /tmp propria sull'host; `sha256sum -c` lì.
2. Con activeRuns 0: `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>` (torna indietro da solo).
3. Sonda del planner: `sudo -n systemd-run --quiet --wait --pipe --collect --nice=19 -p User=daylex-api
   -p SupplementaryGroups=daylex-planning -p WorkingDirectory=/opt/daylex/api /opt/daylex/api/venv/bin/python -c`
   con `conductor.probe("/run/daylex-planner.sock")` (stampa None se va).
4. `python scripts/release_check.py --host trainer --hold released` da src/server. 5. Rimuovere la /tmp.
- Release del client: release-notes.md, `git commit-tree HEAD:src/client -p <main>`, PR, fast-forward di main.

## Aperto, in ordine
- Rilascio di rfc/117, solo con OK: prima il server (dc7cd25), poi il client (release-notes con chat, ripresa,
  export). Ciascun lato senza l'altro si comporta come oggi.
- Prova nell'app reale: togliere la rete per 10-60 s durante un turno; Stop a metà; export chiesto dall'assistente
  con la chat non in vista; due export dello stesso documento.
- Provare rfc/116 nell'app con due account insieme.
- Un'unità daylex-planner@ in failed (12-12 23:48, codice 120 dopo 20 minuti esatti): capire se un turno resta fermo
  fino al tempo massimo.
- Una lettura ferma gli altri slot (2,1 tok/s, `--batch-size 2048`): è una modifica a llama-server, da misurare a parte
  e solo con OK.
- Sviste del 9B che i controlli non vedono (totale o pagina sbagliati, norma lasciata fuori, termini di legge).
- Il pacchetto della chat può sparire del tutto quando `ChatMessage` e `ChatUser` saranno nostri.
- Cifratura dei valori nell'app; libreria da rigenerare entro l'08-01-2027; ULTIMO PASSO: rifare il fine-tuning del 9B.

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d.
- api e llm sono disabilitati all'avvio: dopo un riavvio serve `daylex on`. Snapshot in /srv/daylex/snapshots/.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*, experiments/* (sola
  lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit, i job GPU di chatstory.

## Vincoli
- Mai leggere /etc/daylex/*.env. Solo dati sintetici. Niente notifiche push. Solo metriche delle corse.
- GPU solo via systemd-run --nice=19, ogni corsa in una sua /tmp. Niente apt o /etc senza OK.
- Test solo sul trainer; Flutter in locale a BelowNormal. Commit per percorso; deploy e servizi solo con OK.
- All'utente in italiano, in breve, con gli orari in ora italiana (UTC+1).
