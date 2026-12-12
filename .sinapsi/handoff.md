# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

**Module shelf (2026-12-10).** La libreria Windows è in `C:\@modules`. La repo principale usa tre junction e il worktree `hybrid-reply` ne usa quattro.

## Stato (12-12, ora italiana)
- PRODUZIONE, accesa dalle 19:31:
  - server fbc05ef481af (Daylex e774b99) con agent_providers 0.6.0 = rfc/113, rfc/114 e rfc/115 complete;
  - client v0.1.0-b5201 (daylex-client main f19fb2c = Daylex 3af1ef4 src/client), invariato.
- master = produzione. Albero controllato 61b29898bf04: 1922 passati, 19 saltati, moduli 392; release_check verde.
- AGENTS.md ha modifiche non committate dell'owner: lasciarle.
- Ritorno del codice in produzione:
  - /opt/daylex/api-backups/daylex_server.20261212T183124Z (server ebb085f5905a, rfc/114);
  - /opt/daylex/api-backups/daylex_server.20261210T113420Z (server b6a72c9c2066);
  - oppure lo snapshot `dicembre-rilascio`.
- Shelf `C:\@modules`: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.
- rfc/113, rfc/114 e rfc/115 sono archiviate (archive/rfc-0016): `read_doc("rfc/115")` risponde ancora.

## rfc/115 come funziona
- Claude non scrive il prompt del 9B. Chiama leggi / scrivi_documento / modifica_documento con `ricetta` e
  `obiettivo` (obbligatori) e materiale, dati, istruzioni, vincoli, forma, norme (facoltativi, limitati).
- `agent/recipes.py`: tabella unica di 34 ricette (metodo, errori da evitare, forma, controlli, flag norms /
  playbooks / analysis / critique). `Brief.of` valida la chiamata, `Brief.render` scrive lo scheletro unico.
- Le fasi di una corsa le decidono i flag della ricetta e `norme`. Una richiesta senza Brief (percorso non
  conduttore) usa ancora le regex di prima.
- `leggi_insieme`: 2 o 3 letture (`MAX_TOGETHER`) indipendenti. Il conduttore (`_work`) le lancia insieme con
  `scheduler.merged`, ciascuna in una corsia: `runstate.place(session, lane)` dà «s1» e «s1#1». Esiti «Compito N».
  Solo letture: due compiti che scrivono condividono un documento.
- `Scheduler.row(keys)`: mette da parte una fila di slot liberi e vicini per le corsie di una chiamata
  (`_free_row`, `_in_row`, `LlmClient.processing()` su `/slots`: numeri, nessun testo). Ogni altra generazione
  resta scelta da llama-server. Una sola fila alla volta: una seconda chiamata insieme non ne mette da parte.
- Perché la fila: llama-server (`--parallel 4 --no-kv-unified`) fa un batch solo di slot con numeri consecutivi.
  Sul 9B di produzione: una generazione 61 tok/s; due in 0 e 1, 58 ciascuna; due in 0 e 2, 29; quattro in fila 51.
- Controlli sui conti: `legal/terms.py` scrive nel blocco dei giorni il giorno in cui un termine scade (anche
  all'indietro e in mesi); `terms.counted_ends` dà il giorno del calendario per un termine che il 9B ha contato da
  sé; `provenance.validate_claims` tratta come affermazione sul caso ogni frase che conta un termine da una data
  del caso, anche se non cita pagina né norma.

## Il banco (evals/task_bench.py)
- 17 turni sintetici, Claude e 9B veri, solo sul trainer, un braccio alla volta. Usa il llama-server di produzione
  ma non daylex-api.
- Va lanciato con la produzione ferma o senza utenti: altrimenti misura gli altri. Prima guardare `/slots` e le
  unità `daylex-planner@`; leggere i token al secondo prima dei secondi.
- Gli script di guida sono nello scratchpad della sessione (bench_drive.py, speed.py, show.py, probe_drive.py,
  wait_idle.sh): non sono nel repo e lo scratchpad può sparire. Portarli in evals/ se il banco diventa un passo
  fisso del rilascio.
- Ultima corsa (full18): candidato 17/17 in 376,6 s; base 7c5a41d 15/17 in 377,9 s.
- Contro il prodotto prima dell'RFC: qualità 11,3 contro 9,2 su 13, tempo −28% (il −40% dell'RFC non è raggiunto).

## Come si presenta un turno (rfc/114, src/client/app)
- Regola unica `ConversationPresentation.arrange`: dentro un turno l'ordine è createdAt, parti flow → sources →
  activity. Le fonti sono nascoste finché progress.running; la riga del turno è sempre l'ultima.
- `TurnProgress`: una riga plan_step per passo. `LiveDraft` (run_stream.dart): `reset` sostituisce il testo.

## Streaming lato server
- Catena: modulo `converse(on_text=)` → planner_worker `{"text"}` → conductor `_converse` → evento `text`.
- Bozze: PROGRESS_CHARS 96; `agent/drafts.py` emette `draft`, solo per WRITES_TEXT e solo all'app.

## rfc/113 in breve
- PLANNER_PROVIDER=claude: app.py → agent/conductor.py → worker planner (Claude Agent SDK, strumenti MCP).
- `piano(capito, tipo, passi)` è il primo strumento. WORK = una corsa del 9B per compito; i risultati tornano come
  variabili {RISPOSTA_n}/{NOTA_n}/{DOMANDA_n}/{VERIFICA_n}.

## Manutenzione ed esenzioni
- ATTIVA, 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Chiuderla solo con OK esplicito.

## Fragile / da sapere
- `BEFORE_SWITCH` in test_short_analysis.py e test_norms_card_lines.py fissa l'impronta del prompt d'analisi: cambia
  con ogni blocco che il prompt include. Leggere la nuova impronta dal test fallito.
- Un conto scritto dal server è letto dal 9B come un fatto: non calcolarne uno che la richiesta non chiede.
- Un test di concorrenza non deve dipendere da chi arriva per primo: la controfigura `Routed` (test_conductor.py)
  aspetta che un'altra richiesta le corra accanto.
- `check.snapshot` su Windows non porta il bit eseguibile: l'albero controllato e quello in stage differiscono per
  deploy/backup.sh (100644 contro 100755). Confrontare con `git diff --raw <albero> <albero>`.
- Lo strumento Bash collassa i backslash negli heredoc: regex e script con Edit/Write.
- rollout-api.sh cambia solo daylex_server; se cambia pyproject.toml, `uv pip install --no-deps /opt/daylex/api`.
- daylex-ocr e daylex-ocr-model si fermano e ripartono con daylex-api.
- Mai leggere /etc/daylex/*.env: API_PORT si prende da src/server/deploy/common.env (8787).
- `git diff --check` prima del commit: gli strumenti Windows a volte riscrivono i file in CRLF.

## Release del client (procedura)
1. src/client/release-notes.md (righe «- », 1-12, ≤220 caratteri), validata con release_notes.read().
2. Controllare che il tree di daylex-client/main sia uguale al src/client dell'ultima release.
3. `git commit-tree HEAD:src/client -p <main>`, push su un ramo, PR.
4. Con la CI verde, il fast-forward di main È la release. Seguire «Build and publish desktop» e «PWA» fino alla fine.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` (e `vendorable.py export .` se cambia un modulo), con SHA256SUMS,
   in una /tmp propria sull'host (mktemp).
2. Con activeRuns 0: prima i moduli cambiati, poi `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`
   (ferma e riavvia l'API, controlla health sul nuovo source, torna indietro da solo).
3. Probe del conduttore (`conductor.probe("/run/daylex-planner.sock")` dal venv dell'API);
   `python scripts/release_check.py --host trainer --hold released` da src/server.
4. Rimuovere la cartella /tmp.

## Aperto, in ordine
- Prova nell'app reale con il server nuovo: una richiesta con due o tre domande distinte (deve usare
  `leggi_insieme`), una verifica di termini, una diffida. Dopo il rilascio non è stata fatta.
- Ogni generazione in fila, non solo le corsie di una chiamata: due utenti insieme cadono in slot a caso (banco
  full17: 35 tok/s). Piazzare tutto sposta una corsa dallo slot che tiene il suo prompt in cache (33 000 token su
  40 000): serve una RFC e una misura con due utenti simulati. L'alternativa è il KV unificato di llama-server, che
  è una modifica al servizio (OK esplicito).
- Tempo di un turno: resta nei giri di Claude e nella lunghezza di ciò che il 9B scrive.
- Il blocco dei giorni tiene i termini scritti nelle carte, non quelli fissati dalle norme (60 giorni dell'art. 644
  c.p.c.): il controllo corregge il giorno, non la conclusione.
- Il controllo di copia rifiuta la prima `leggi_insieme` di Claude quando l'avvocato fa domande brevi: un giro in più.
- Passano la provenienza: una durata che non è sulla pagina citata; un articolo attribuito a una pagina che non lo
  nomina (art. 1493 c.c. per 1492).
- Norme superflue nella ricerca per una diffida. Sviste del 9B che i controlli non vedono (una norma dell'atto
  lasciata fuori da un'analisi, l'ordine di una cronologia, un ruolo sbagliato). Il 9B a volte risponde
  `{"note": "…"}` (la pipeline lo apre).
- Ripetizione a coppia (non scatta sotto Claude); cifratura dei valori nell'app.
- Libreria da rigenerare entro l'08-01-2027. Audit visivo del client (in pausa, .claude/worktrees/client-audit).
- ULTIMO PASSO, molto più avanti: rifare il fine-tuning del 9B con tutti gli strumenti in italiano (rfc/113).

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d. INTAKE_SLOT e INTAKE_PREFIX off.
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
