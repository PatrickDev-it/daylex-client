# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (10-12, 04:05 ora italiana)
- Daylex master: d16c447 console admin, dd58df9 server rfc/113 § Piano, 3ad308a client (risposte semplici),
  4f7f1b6 note di rilascio; poi il commit di memoria. Albero pulito salvo .sinapsi.
- PRODUZIONE: server b6a72c9c2066 (tutto master), client v0.1.0-b4801 (daylex-client main e6429f9, PR #8).
- Ritorno del codice: /opt/daylex/api-backups/daylex_server.20261210T024042Z (prima di questo deploy, f8976557f123),
  oppure ...20261210T012247Z, oppure snapshot `dicembre-rilascio`.
- /opt/daylex/src/server/deploy ha admin-console.sh, rollout-api.sh e install.sh di HEAD. Restano diversi da HEAD
  (non toccati): common.env, daylex-api.service.d/*, daylex-planner@.service, personal-planner.sh (le unità vere
  sono in /etc/systemd).
- Shelf `D:\@modules`: agent_providers 0.5.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo
  shelf. Prima di toccarlo leggere il suo AGENTS.md.

## Come si presenta un turno nell'app (src/client/app)
- `ConversationPresentation.arrange` (presentation/conversation_presentation.dart) è l'unica regola: ordina per
  createdAt, divide ai messaggi dell'utente, mostra per turno attività → parole → risultato → fonti (TurnPart).
  Nasconde: tool_call riusciti (restano quelli in errore o interrotti), workflowDetail (diff di pagina), la
  document_card di un documento con change_summary. I dati e l'archivio non cambiano.
- `TurnProgress` (turn_progress.dart): un solo messaggio progress con steps, plan e `now`. `now` arriva da
  AgentController._update ogni volta che cambia `activity` dello stato: è la sola fonte di «cosa sto facendo».
- `ProgressCard` (ui/chat/components/progress_timeline.dart): in corso mostra il passo del piano in corso (o `now`),
  il dettaglio, il tempo e la lista; a turno finito si chiude in «Fatto in … · n di m passi»; si apre sul piano e
  sulle operazioni.
- Valori: `withValues` (copia, piano) e `markedValues` (risposta: valori ≤120 caratteri, su una riga, diventano
  `==…==` con i caratteri Markdown escapati). Li legge `_MarkSyntax` in agent_markdown.dart; anche typed_reply
  `_atomic` li tratta come atomi. `ChatValues` sta in chat_values.dart.
- Norme ed evidenze: CardExpansion chiusa in CardWidth.wide.
- Composer: nessuna barra di stato, i suggerimenti solo a riposo.
- Test: assistant_plan_test (piano, ProgressCard, markedValues, arrange), legal_cards, progressive_work,
  chat_presentation.

## rfc/113 come funziona (`read_doc("rfc/113")`)
- PLANNER_PROVIDER=claude: app.py → agent/conductor.py → worker planner (Claude Agent SDK, strumenti MCP).
- Claude riceve il messaggio come scritto, i materiali come variabili ({DOC_n}, {DOCUMENTO}) e gli strumenti di
  agent/catalog.py (unica definizione, SYSTEM_PROMPT in italiano e in prima persona, con lo stile Markdown).
- `piano(capito, tipo, passi)` è il primo strumento: `capito` è il primo testo; `tipo` risposta|lavoro; i passi sono
  l'evento `plan`, aggiornato da `passo` su ogni chiamata.
- WORK (leggi, scrivi_documento, modifica_documento): una corsa del 9B per compito. Solo leggi dà
  {RISPOSTA_n}/{NOTA_n}; la domanda finale del 9B diventa {DOMANDA_n}; i resoconti del server diventano
  {VERIFICA_n} con i conteggi.
- Cronologia per Claude (`conductor.seen`): niente riga 📎; dell'assistente solo i paragrafi con impronta in `said`.

## Console admin
- Servita da daylex_server/admin_dist, un link a /opt/daylex/admin-assets/<build> (oggi 1db097dfe926-rvdy6388).
  La regola è `carry_admin_console` in deploy/admin-console.sh (install.sh, rollout-api.sh); release_check ha la
  sezione `console`.

## Manutenzione ed esenzioni
- ATTIVA, 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Chiuderla solo con OK esplicito.
- Senza console: OperationsStore("/var/lib/daylex/operations.sqlite").maintenance(...) come root nel venv API.
- La cancellazione di un account toglie la sua esenzione; resta aperto il caso di un account solo revocato.

## Fragile / da sapere
- arrange ordina per createdAt: in produzione ChatClock è crescente, ma in un test un messaggio con
  DateTime.now() costruito dopo può finire nel turno sbagliato. Usare lo stesso ChatClock.
- L'evidenza è un TextStyle.backgroundColor: copre tutta l'altezza della riga (line-height 1.6). Va bene così, ma un
  valore che va a capo si spezza in due blocchi.
- Le conversazioni nate prima della nota `said` mostrano a Claude le vecchie risposte come testo non disponibile.
- rollout-api.sh aggiorna solo il pacchetto: se cambia pyproject.toml, `uv pip install --no-deps` (lessons 10-12).
- La ripetizione a coppia (Pair.reruns) non scatta sotto Claude: decidere se riattivarla o toglierla.
- Valori delle variabili in chiaro nel file della chat; la risposta di Claude non arriva in streaming.
- Flutter in locale: server_trust_test fallisce senza openssl. «Invalid SDK hash»: cancellare
  src/client/app/.dart_tool/hooks_runner. I golden falliti finiscono in test/failures/: cancellarli.
- Su Windows `check.py ... *> file` scrive UTF-16: leggerlo con Get-Content.
- Il probe del conduttore (conductor.probe) si lancia come root dal venv API su /run/daylex-planner.sock.

## Release del client (procedura)
1. Riscrivere src/client/release-notes.md (righe «- », 1-12, ≤220 caratteri), validare con release_notes.read().
2. `git commit-tree HEAD:src/client -p <main del client>`, push su un ramo, PR.
3. Con la CI verde, il fast-forward di main È la release (Build and publish desktop + PWA). Serve l'OK.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` con SHA256SUMS, in una /tmp propria sull'host; moduli cambiati da
   `vendorable.py export`, unità cambiate con daemon-reload; script di deploy cambiati in /opt/daylex/src/server/deploy
   (`sudo -n install -o root -g root -m 0664`).
2. Con activeRuns 0: `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`.
3. Probe del conduttore; `python scripts/release_check.py --host trainer --hold released`.
4. Rimuovere la cartella /tmp.

## Aperto, in ordine
- Prova nell'app reale con b4801: saluto, domanda di sola risposta, diffida su due allegati. Controllare la riga del
  lavoro, il piano, i valori evidenziati, le fonti chiuse e la prima persona.
- Ripetizione a coppia; cifratura dei valori nell'app; streaming della risposta di Claude.
- Rami remoti vecchi di daylex-client (simpler-replies, rfc-113-assistant-actions…) da potare quando serve.
- Libreria da rigenerare entro l'08-01-2027. Audit visivo del client (in pausa, .claude/worktrees/client-audit).
- ULTIMO PASSO, molto più avanti: rifare il fine-tuning del 9B con tutti gli strumenti in italiano (rfc/113).

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d.
- Unità: api, llm, ocr, ocr-model, priority, grammar, retrieval, planner.socket. api e llm sono disabled al boot:
  dopo un riavvio serve `daylex on`. Snapshot in /srv/daylex/snapshots/{novembre,dicembre,dicembre-rilascio}.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*, experiments/* (sola
  lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit, i job GPU di chatstory.

## Vincoli
- Mai leggere /etc/daylex/*.env. Solo dati sintetici. Niente notifiche push.
- Mai leggere documenti o contenuto delle corse: solo metriche.
- GPU solo via systemd-run --nice=19, ogni corsa in una sua /tmp. Niente apt o /etc senza OK.
- Test solo sul trainer; Flutter in locale a BelowNormal. Commit per percorso; deploy e servizi solo con OK.
- All'utente in italiano, in breve, con gli orari in ora italiana (UTC+1).
