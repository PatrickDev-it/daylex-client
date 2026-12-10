# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (10-12, ora italiana)
- Daylex master: 0620af7 server rfc/114, 93d21b5 client rfc/114, poi il commit di memoria. Albero pulito salvo .sinapsi.
- PRODUZIONE INVARIATA: server b6a72c9c2066, client v0.1.0-b4801 (daylex-client main e6429f9, PR #8).
- rfc/114 è implementato ma NON rilasciato. Release del client e deploy del server aspettano l'OK esplicito dell'owner.
- Shelf `D:\@modules`: agent_providers 0.6.0 (nuovo, release 3311d60), page_ocr 0.6.1, doc_extract 0.11.1;
  bounded_planner 0.5.1 solo sullo shelf. Prima di toccarlo leggere il suo AGENTS.md.
- Ritorno del codice in produzione: /opt/daylex/api-backups/daylex_server.20261210T024042Z, oppure lo snapshot `dicembre-rilascio`.

## Deploy di rfc/114 (quando c'è l'OK)
- Il server richiede agent_providers 0.6.0: planner_worker passa `on_text` a converse, e con 0.5.0 ogni turno di
  Claude fallisce. Il modulo va esportato insieme (`vendorable.py export`) e installato nel venv API prima del rollout;
  poi riavviare il planner (daylex-planner@).
- Il client nuovo con il server vecchio funziona: niente `draft`, niente `text` intermedi. Il server nuovo con il client
  vecchio pure: `draft` viene ignorato (`_ => null`). L'ordine consigliato è prima il server, poi il client.

## Come si presenta un turno (rfc/114, src/client/app)
- La regola è una sola, `ConversationPresentation.arrange`. Dentro un turno l'ordine è createdAt, con le parti
  `TurnPart.flow` → `sources` → `activity`. Le fonti restano nascoste finché progress.running. La riga del turno è
  sempre l'ultima.
- `TurnProgress` (turn_progress.dart): una riga plan_step per ogni passo che lascia pending, aggiornata sul posto, con
  `seconds` quando finisce. La card progress usa `rows: true`: titolo = cosa sta facendo ora; in corso mostra «Poi» con
  i passi in attesa; a turno finito «Fatto in …».
- `LiveDraft` (run_stream.dart):
  - con `reset` sostituisce il testo, altrimenti lo continua;
  - `settle(name)` porta la card a done se la chiamata corrisponde (e la nasconde: c'è la card del documento),
    altrimenti a rejected, «Bozza non applicata», con il testo svuotato.
  - chat_archive riporta una bozza in corso a rejected e un plan_step in corso a pending.
- `TurnSources` (turn_sources.dart) fonde norme ed evidenze dello stesso turno nella prima card (`merged`).
- `UiComponents.flow` = {planStep, draft}: sono fuori da `all`, quindi niente impostazioni né fromAgent; `drawn` è
  quello che il registro disegna.
- Durante lo streaming chat_view toglie un `{VAR` aperto (withoutOpenVariable) prima di markedValues.

## Streaming lato server
- Catena: modulo `converse(on_text=)` → planner_worker `{"text"}` → conductor `_converse` → evento `text`.
- Il conductor registra le impronte `said` del segmento quando si chiude (alla chiamata successiva o alla fine) e
  mette "\n\n" fra un segmento e l'altro. Il `reply` finale va solo se il testo normalizzato non è già contenuto in
  quello mostrato.
- Bozze: kit/llm.py `PROGRESS_CHARS` = 96. `agent/drafts.py`:
  - `opened` è il parser JSON tollerante, `markdown` fa il rendering;
  - `Drafts.follow` produce `protocol.draft(name, piece, reset)`, solo per WRITES_TEXT;
  - va solo all'app, mai a Claude.

## rfc/113 come funziona (`read_doc("rfc/113")`)
- PLANNER_PROVIDER=claude: app.py → agent/conductor.py → worker planner (Claude Agent SDK, strumenti MCP).
- Claude riceve il messaggio così come è scritto, i materiali come variabili ({DOC_n}) e gli strumenti di
  agent/catalog.py (SYSTEM_PROMPT in italiano, in prima persona).
- `piano(capito, tipo, passi)` è il primo strumento; i passi diventano l'evento `plan`, aggiornato da `passo`.
- WORK (leggi, scrivi_documento, modifica_documento): una corsa del 9B per compito. I risultati tornano come
  {RISPOSTA_n}/{NOTA_n}/{DOMANDA_n}/{VERIFICA_n}.
- La cronologia vista da Claude (`conductor.seen`) contiene, dell'assistente, solo i paragrafi con impronta in `said`.

## rfc/115 (PROPOSED, non iniziato)
- I compiti al 9B diventano istruzioni strutturate, verticali e piccole scritte da Claude: cosa fare e cosa non fare,
  e niente dossier o to-do generici per una semplice domanda. Leggerlo prima di toccare catalog.py o i prompt del 9B.

## Console admin
- Servita da daylex_server/admin_dist, un link a /opt/daylex/admin-assets/<build>. La regola è `carry_admin_console`
  in deploy/admin-console.sh; release_check ha la sezione `console`.

## Manutenzione ed esenzioni
- ATTIVA, 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Chiuderla solo con OK esplicito.
- La cancellazione di un account toglie la sua esenzione; resta aperto il caso di un account solo revocato.

## Fragile / da sapere
- arrange ordina per createdAt: nei test usare lo stesso ChatClock (un DateTime fisso finisce nel turno sbagliato).
- Le card plan_step e draft non sono negli snapshot delle impostazioni: se finiscono in `all`, il golden settings fallisce.
- Una bozza molto lunga resta in memoria nel messaggio finché la chiamata non arriva; poi viene svuotata.
- Le conversazioni nate prima della nota `said` mostrano a Claude le vecchie risposte come testo non disponibile.
- rollout-api.sh aggiorna solo il pacchetto: se cambia pyproject.toml, `uv pip install --no-deps` (lessons 10-12).
- La ripetizione a coppia (Pair.reruns) non scatta sotto Claude.
- I valori delle variabili sono in chiaro nel file della chat.
- Flutter in locale: server_trust_test fallisce senza openssl. Con «Invalid SDK hash» cancellare
  .dart_tool/hooks_runner. I golden falliti finiscono in test/failures/: cancellarli.
- I file toccati da strumenti Windows possono tornare CRLF: `git diff --check` prima del commit.

## Release del client (procedura)
1. src/client/release-notes.md è già riscritta per rfc/114 e validata con release_notes.read().
2. `git commit-tree HEAD:src/client -p <main del client>`, push su un ramo, PR.
3. Con la CI verde il fast-forward di main È la release. Serve l'OK.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` con SHA256SUMS, in una /tmp propria sull'host. I moduli cambiati
   (adesso agent_providers 0.6.0) passano da `vendorable.py export`. Gli script di deploy cambiati vanno in
   /opt/daylex/src/server/deploy.
2. Con activeRuns 0: `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`; riavviare il planner.
3. Probe del conduttore; `python scripts/release_check.py --host trainer --hold released`.
4. Rimuovere la cartella /tmp.

## Aperto, in ordine
- OK dell'owner per il deploy (server + agent_providers 0.6.0) e la release del client di rfc/114.
- Prova nell'app reale: domanda di sola risposta (il testo deve scorrere), diffida su due allegati (la bozza dal
  vivo, i passi in basso, le fonti una sola volta alla fine).
- rfc/115: prompt al 9B piccoli e verticali.
- Ripetizione a coppia; cifratura dei valori nell'app.
- Libreria da rigenerare entro l'08-01-2027. Audit visivo del client (in pausa, .claude/worktrees/client-audit).
- ULTIMO PASSO, molto più avanti: rifare il fine-tuning del 9B con tutti gli strumenti in italiano (rfc/113).

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d.
- api e llm sono disabled al boot: dopo un riavvio serve `daylex on`. Snapshot in /srv/daylex/snapshots/.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*, experiments/* (sola
  lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit, i job GPU di chatstory.

## Vincoli
- Mai leggere /etc/daylex/*.env. Solo dati sintetici. Niente notifiche push.
- Mai leggere documenti o contenuto delle corse: solo metriche.
- GPU solo via systemd-run --nice=19, ogni corsa in una sua /tmp. Niente apt o /etc senza OK.
- Test solo sul trainer; Flutter in locale a BelowNormal. Commit per percorso; deploy e servizi solo con OK.
- All'utente in italiano, in breve, con gli orari in ora italiana (UTC+1).
