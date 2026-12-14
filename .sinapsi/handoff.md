# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

**Module shelf (2026-12-10).** La libreria Windows è in `C:\@modules`; la repo principale usa tre junction e il
worktree `hybrid-reply` quattro.

## Stato (14-12, ora italiana)
- PRODUZIONE:
  - server 54ccb153a65d (Daylex dc7cd25, rfc/117) dalle 02:22 del 14-12;
  - client v0.1.0-b5501 (daylex-client main 40d633a) dalle 03:19, desktop e PWA;
  - agent_providers 0.6.0; release_check verde su tutte le sezioni.
- master spinto sul remoto `daylex-client` (non esiste `origin`): `git push daylex-client master`.
- Non committati e dell'owner: AGENTS.md, .sinapsi/summary.md, .sinapsi/project-map.md. Lasciarli.
- Ritorno del codice server: /opt/daylex/api-backups/daylex_server.20261214T012251Z (c79edbb9277d, rfc/116), poi
  daylex_server.20261212T234725Z (fbc05ef481af), oppure lo snapshot `dicembre-rilascio`.
  - Il server di rfc/116 ignora l'header di ripresa: la b5501 trova 404 e chiude il turno come prima.
- Shelf: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.
- rfc/113-115 in archive/rfc-0016, rfc/116 in archive/rfc-0017, rfc/117 in archive/rfc-0018.

## rfc/117 come funziona
- Server: `agent/feeds.py`.
  - `X-Run-Resume: 1` su `POST /v1/agent/runs` mette la corsa in un feed; la risposta porta `X-Run-Id`.
  - `GET /v1/agent/runs/{sid}/events?run=&after=n` rende le righe dopo la n-esima, poi quelle vive (404 se non c'è più).
  - `POST .../stop {"run"}` ferma la corsa (idempotente).
  - Un feed che nessuno legge si ferma dopo `RESUME_GRACE_S` = 120 s.
  - Una nuova corsa sulla stessa sessione ferma la precedente.
- Client: `http_agent_client.dart`.
  - `_post(resumable:)` imposta l'header prima del corpo.
  - Ripresa a 1, 2, 4, 8 e poi ogni 15 s per tutta la grazia; una riga illeggibile si richiede una volta.
  - `onCancel` manda Stop.
  - Sul web c'è l'adattatore `core/platform/http_transport_web.dart` (Fetch): ogni membro nuovo di dart:io usato su
    richiesta o risposta va aggiunto lì; prova con `python scripts/test-web.py` da src/client.
- Chat: `ChatLog` e `Transcript`, segui-fondo in transcript_scroll.dart. `CardExpansion` e `_ProgressCardState`
  restano vive quando l'utente ne ha cambiato lo stato.
- Export:
  - quello dell'assistente va in `downloadsDir()` con `freePath`; la finestra compare solo se manca la cartella;
  - per versione, `documentReviewProvider(doc)`; `ExportStopped(busy/unreviewed)`;
  - `DocLanguage` tiene carta, CSV e BOM.
- CI del rilascio: scripts/test.sh esegue ogni `*_test.dart` sotto test/ (anche test/document_export).

## rfc/116 (agent/scheduler.py), in breve
- Il server sceglie lo slot di ogni generazione del 9B (`id_slot`); llama-server `--parallel 4 --no-kv-unified`
  decodifica insieme solo slot consecutivi.
- `Scheduler._place`: meno code con chi genera, poi lo slot che tiene il prompt (`_wrote`), mai la casa recente di
  un'altra conversazione (`HOME_S` = 300 s), poi vicino alle case, poi il più vecchio.
- `_set_aside` manda in RAM il prompt di uno slot lasciato: 0,65 s invece di 5,3 s.
- llama-server commit 15fcfc7, sorgente in /opt/daylex/src/llama.cpp-15fcfc7357f8.

## Il resto di rfc/115
- `ricetta` e `obiettivo` per leggi / scrivi_documento / modifica_documento (agent/recipes.py, 34 ricette).
- `leggi_insieme` fa 2-3 letture indipendenti; `legal/terms.py` e `provenance.validate_claims` controllano i termini.

## Il banco (evals/task_bench.py)
- 17 turni sintetici, Claude e 9B veri, solo sul trainer; `--users N`. Usa il llama-server di produzione: prima
  controllare `/slots` e le unità `daylex-planner@`.

## Manutenzione
- ATTIVA, con 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Si chiude solo con OK esplicito.

## Fragile / da sapere
- Comandi ssh lanciati da PowerShell con virgolette annidate si rompono: mettere il passo in uno script (LF), copiarlo
  con scp nella /tmp del rilascio ed eseguirlo. I messaggi di commit vanno da file (`git commit -F`).
- I golden test/goldens/readiness/workspace-* sono rigenerati su Windows.
- La telemetria dei tempi di una corsa ripresa copre solo la prima connessione.
- `BEFORE_SWITCH` (test_short_analysis.py, test_norms_card_lines.py) fissa l'impronta del prompt d'analisi.
- Un conto scritto dal server il 9B lo legge come un fatto: non calcolarne uno che la richiesta non chiede.
- `check.snapshot` su Windows non porta il bit eseguibile: `git diff --raw <albero>:src/server HEAD:src/server`.
- rollout-api.sh cambia solo daylex_server. Se cambia pyproject.toml: `uv pip install --no-deps /opt/daylex/api`.
- daylex-ocr e daylex-ocr-model si fermano e ripartono con daylex-api. API_PORT 8787 (deploy/common.env del repo).
- Le righe 168-170 di `lessons` sono in italiano e lunghe: il file è in inglese a 120 colonne.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` con SHA256SUMS, in una /tmp propria sull'host; `sha256sum -c` lì.
2. Con activeRuns, generating e queued a 0: `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`.
3. Sonda del planner: `sudo -n systemd-run --quiet --wait --pipe --collect --nice=19 -p User=daylex-api
   -p SupplementaryGroups=daylex-planning -p WorkingDirectory=/opt/daylex/api /opt/daylex/api/venv/bin/python -c`
   con `asyncio.run(conductor.probe("/run/daylex-planner.sock"))` (stampa None se va).
4. `python scripts/release_check.py --host trainer --hold released` da src/server. 5. Rimuovere la /tmp.
- Release del client:
  - release-notes.md, poi `git commit-tree HEAD:src/client -p <main>`;
  - push su un ramo e PR;
  - con la CI verde, fast-forward di main (`git push daylex-client <sha>:refs/heads/main`); i flussi PWA e desktop
    pubblicano da soli.

## Aperto, in ordine
- Prova nell'app reale della b5501:
  - rete tolta per 10-60 s durante un turno;
  - Stop a metà;
  - export chiesto dall'assistente con la chat non in vista;
  - due export dello stesso documento.
- Provare rfc/116 nell'app con due account insieme.
- Un'unità daylex-planner@ è in failed (12-12 23:48, codice 120 dopo 20 minuti esatti): capire se un turno resta
  fermo fino al tempo massimo.
- Una lettura ferma gli altri slot (2,1 tok/s, `--batch-size 2048`): modifica a llama-server, solo con OK.
- Sviste del 9B che i controlli non vedono (totale o pagina sbagliati, norma lasciata fuori, termini di legge).
- Il pacchetto della chat può sparire quando `ChatMessage` e `ChatUser` saranno nostri.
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
