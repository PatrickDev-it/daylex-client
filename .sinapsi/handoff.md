# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (10-12, ora italiana)
- PRODUZIONE:
  - server ebb085f5905a (Daylex 0620af7 = master per src/server) con agent_providers 0.6.0;
  - client v0.1.0-b5201 (daylex-client main f19fb2c = Daylex 3af1ef4 src/client).
- rfc/114 è in produzione. rfc/115 è PROPOSED e non iniziato.
- Ritorno del codice:
  - /opt/daylex/api-backups/daylex_server.20261210T113420Z (server b6a72c9c2066);
  - modulo: /opt/daylex/api-backups/modules.agent_providers.20261210T113410Z (0.5.0). Con il server vecchio si
    torna anche al modulo vecchio, ma 0.6.0 è retrocompatibile e può restare.
  - oppure lo snapshot `dicembre-rilascio`.
- Shelf `D:\@modules`: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.
- Sono rimasti sul remoto i rami di daylex-client: rfc-114-live-turn, export-test-size e i più vecchi; si potano quando serve.

## Come si presenta un turno (rfc/114, src/client/app)
- La regola è una sola, `ConversationPresentation.arrange`: dentro un turno l'ordine è createdAt, con le parti
  flow → sources → activity. Le fonti sono nascoste finché progress.running; la riga del turno è sempre l'ultima.
- `TurnProgress`: una riga plan_step per ogni passo che parte, aggiornata sul posto e con `seconds` alla fine. La
  card progress usa `rows: true`: mostra cosa sta facendo ora, «Poi» con i passi in attesa e infine «Fatto in …».
- `LiveDraft` (run_stream.dart):
  - `reset` sostituisce il testo, altrimenti lo continua;
  - `settle(name)` porta la card a done (nascosta: c'è la card del documento) oppure a rejected, «Bozza non
    applicata»;
  - chat_archive riporta lo stato «in corso» a rejected (bozza) e a pending (passo).
- `TurnSources` fonde norme ed evidenze dello stesso turno nella prima card.
- `UiComponents.flow` = {planStep, draft}: sta fuori da `all`, cioè niente impostazioni né fromAgent.
- Durante lo streaming chat_view toglie un `{VAR` rimasto aperto (withoutOpenVariable).

## Streaming lato server
- Catena: modulo `converse(on_text=)` → planner_worker `{"text"}` → conductor `_converse` → evento `text`.
- Le impronte `said` di un segmento si registrano quando il segmento si chiude. Il `reply` finale va solo se non è
  già stato mostrato.
- Bozze: PROGRESS_CHARS 96. `agent/drafts.py` (`opened`, `markdown`, `Drafts.follow`) emette `draft`, solo per
  WRITES_TEXT e solo all'app.

## rfc/113 come funziona (`read_doc("rfc/113")`)
- PLANNER_PROVIDER=claude: app.py → agent/conductor.py → worker planner (Claude Agent SDK, strumenti MCP).
- Claude riceve il messaggio come è scritto, i materiali come variabili e gli strumenti di agent/catalog.py.
- `piano(capito, tipo, passi)` è il primo strumento. WORK = una corsa del 9B per compito; i risultati tornano come
  variabili {RISPOSTA_n}/{NOTA_n}/{DOMANDA_n}/{VERIFICA_n}.
- Cronologia vista da Claude (`conductor.seen`): dell'assistente, solo i paragrafi con impronta in `said`.

## rfc/115 (PROPOSED)
- I compiti al 9B diventano istruzioni strutturate, verticali e piccole scritte da Claude, con cosa fare e cosa non
  fare; niente dossier per una semplice domanda. Leggerlo prima di toccare catalog.py o i prompt del 9B.

## Manutenzione ed esenzioni
- ATTIVA, 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Chiuderla solo con OK esplicito.

## Fragile / da sapere
- arrange ordina per createdAt: nei test usare lo stesso ChatClock.
- plan_step e draft fuori da `all`: se ci finiscono, il golden delle impostazioni fallisce.
- Un test di assenza deve cercare la cosa in sé, non lettere che un percorso casuale può contenere (lessons 10-12).
- Le conversazioni nate prima della nota `said` mostrano a Claude le vecchie risposte come testo non disponibile.
- rollout-api.sh cambia solo daylex_server:
  - se cambia pyproject.toml, `uv pip install --no-deps /opt/daylex/api`;
  - un modulo nuovo va installato a mano prima del rollout (lessons 10-12).
- Mai leggere /etc/daylex/*.env, neanche per la porta: API_PORT si prende da src/server/deploy/common.env (8787).
- Flutter in locale: server_trust_test fallisce senza openssl; con «Invalid SDK hash» cancellare
  .dart_tool/hooks_runner.
- `git diff --check` prima del commit: gli strumenti Windows a volte riscrivono i file in CRLF.

## Release del client (procedura)
1. src/client/release-notes.md (righe «- », 1-12, ≤220 caratteri), validata con release_notes.read().
2. Controllare che il tree di daylex-client/main sia uguale al src/client dell'ultima release.
3. `git commit-tree HEAD:src/client -p <main>`, push su un ramo, PR.
4. Con la CI verde, il fast-forward di main È la release. Seguire «Build and publish desktop» e «PWA» fino alla fine:
   un test può fallire solo su main.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` e `vendorable.py export .`, con SHA256SUMS, in una /tmp propria
   sull'host (mktemp).
2. Con activeRuns 0: prima i moduli cambiati, poi `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`.
3. Probe del conduttore (cd /opt/daylex/api, sudo -n venv python, `probe("/run/daylex-planner.sock")`);
   `python scripts/release_check.py --host trainer --hold released`.
4. Rimuovere la cartella /tmp.

## Aperto, in ordine
- Prova nell'app reale con b5201:
  - domanda di sola risposta: il testo deve scorrere;
  - diffida su due allegati: bozza dal vivo, passi in basso, fonti una volta alla fine.
- rfc/115: prompt al 9B piccoli e verticali.
- Ripetizione a coppia (non scatta sotto Claude); cifratura dei valori nell'app.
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
