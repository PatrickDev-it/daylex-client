# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

**Module shelf migration (2026-12-10).** La libreria Windows è in `C:\@modules`. La repo principale usa tre junction e il worktree `hybrid-reply` ne usa quattro. I permessi locali di Claude seguono lo stesso percorso.

## Stato (12-12, ora italiana)
- PRODUZIONE (invariata):
  - server ebb085f5905a (Daylex 0620af7) con agent_providers 0.6.0;
  - client v0.1.0-b5201 (daylex-client main f19fb2c = Daylex 3af1ef4 src/client).
- master: server 7c5a41d = rfc/115 costruita, verde sul trainer (albero e59ad13a86b9: 1899 passati, moduli 392),
  NON rilasciata. Nessuna modifica a src/client né al protocollo (gen_dart verde).
- AGENTS.md ha modifiche non committate dell'owner: lasciarle.
- Ritorno del codice in produzione:
  - /opt/daylex/api-backups/daylex_server.20261210T113420Z (server b6a72c9c2066);
  - modulo: /opt/daylex/api-backups/modules.agent_providers.20261210T113410Z (0.5.0);
  - oppure lo snapshot `dicembre-rilascio`.
- Shelf `C:\@modules`: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.

## rfc/115 come funziona (`read_doc("rfc/115")`)
- Claude non scrive il prompt del 9B. Chiama leggi / scrivi_documento / modifica_documento con `ricetta` e
  `obiettivo` (obbligatori) e materiale, dati, istruzioni, vincoli, forma, norme (facoltativi, limitati).
- `agent/recipes.py`: tabella unica di 34 ricette (metodo, errori da evitare, forma, controlli, flag norms /
  playbooks / analysis / critique). `Brief.of` valida la chiamata, `Brief.render` scrive lo scheletro unico.
- Le fasi di una corsa le decidono i flag della ricetta e `norme` (admission.py, pipeline.py, runs.py). Una
  richiesta senza Brief (percorso non conduttore) usa ancora le regex di prima.
- `router.calculations`: i conti del server (giorni tra le date, scadenze) arrivano anche a un compito senza norme.
- `conductor._values`: `valori` estratti come stringhe; `variables.unclaimable` dice perché un nome è rifiutato.

## Il banco (evals/task_bench.py)
- 13 turni sintetici, Claude e 9B veri, solo sul trainer. Un caso con `writes=True` deve lasciare un documento.
- Gli script di guida erano nello scratchpad della sessione (bench_drive.py, judge_prep.py): non sono nel repo.
  Per rifarlo: spedire HEAD e albero di lavoro in una /tmp del trainer, lanciare il banco su ciascuno con
  systemd-run --nice=19, confrontare. Portarli in evals/ se il banco diventa un passo fisso del rilascio.
- Risultato: ultime tre corse cand 13/13 contro base 9-10/13; tempo −28% sulla media di 12 corse (−19% sulle ultime
  tre); giudice alla cieca 9 a 2 con 2 pari. Il criterio «−40%» dell'RFC non è raggiunto.

## Come si presenta un turno (rfc/114, src/client/app)
- Regola unica `ConversationPresentation.arrange`: dentro un turno l'ordine è createdAt, parti flow → sources →
  activity. Le fonti sono nascoste finché progress.running; la riga del turno è sempre l'ultima.
- `TurnProgress`: una riga plan_step per passo, aggiornata sul posto. `LiveDraft` (run_stream.dart): `reset`
  sostituisce il testo; `settle(name)` porta la card a done o a rejected.
- `UiComponents.flow` = {planStep, draft}: fuori da `all`.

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
  con ogni blocco che il prompt include (anche il blocco dei giorni). Leggere la nuova impronta dal test fallito.
- Un conto scritto dal server è letto dal 9B come un fatto: non calcolarne uno che la richiesta non chiede
  (`terms._measured` toglie i termini «da concedere»).
- Lo strumento Bash collassa i backslash negli heredoc: regex con Edit/Write, e scansione dei byte < 32 sui .py
  toccati prima di un check sull'host.
- arrange ordina per createdAt: nei test usare lo stesso ChatClock.
- rollout-api.sh cambia solo daylex_server; se cambia pyproject.toml, `uv pip install --no-deps /opt/daylex/api`.
- Mai leggere /etc/daylex/*.env: API_PORT si prende da src/server/deploy/common.env (8787).
- `git diff --check` prima del commit: gli strumenti Windows a volte riscrivono i file in CRLF.

## Release del client (procedura)
1. src/client/release-notes.md (righe «- », 1-12, ≤220 caratteri), validata con release_notes.read().
2. Controllare che il tree di daylex-client/main sia uguale al src/client dell'ultima release.
3. `git commit-tree HEAD:src/client -p <main>`, push su un ramo, PR.
4. Con la CI verde, il fast-forward di main È la release. Seguire «Build and publish desktop» e «PWA» fino alla fine.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` e `vendorable.py export .`, con SHA256SUMS, in una /tmp propria
   sull'host (mktemp).
2. Con activeRuns 0: prima i moduli cambiati, poi `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`.
3. Probe del conduttore; `python scripts/release_check.py --host trainer --hold released`.
4. Rimuovere la cartella /tmp.
- rfc/115 non cambia moduli né pyproject: è un rollout del solo codice.

## Aperto, in ordine
- Decisione dell'owner: rilasciare rfc/115 (qualità sopra, tempo −28% e non −40%) oppure prima il punto 4.
- rfc/115 punto 4: compiti indipendenti in parallelo sugli slot del 9B (LLM_PARALLEL=4).
- Punti aperti di rfc/115: termini all'indietro («70 giorni prima dell'udienza») e in mesi nel blocco dei conti;
  durate non confrontate con la pagina citata; norme superflue nella ricerca per una diffida; lunghezza di un
  «parere breve»; ordine delle righe in una cronologia.
- Prova nell'app reale con b5201 (testo che scorre, bozza dal vivo, fonti una volta alla fine).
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
