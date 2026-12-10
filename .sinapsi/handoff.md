# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (10-12, rfc/113 in produzione)
- Daylex master a 783d192, più il commit di memoria. Commit di rfc/113:
  - 5e88e7c server;
  - 44fd1e2 client;
  - 783d192 note di rilascio.
- L'ultimo check completo è verde (09/10-12), con `python check.py --host trainer`:
  - server 1848 passati, 19 saltati;
  - moduli 392; ruff ok; gen_dart current; tripwire 0.
- Flutter in locale, a priorità BelowNormal:
  - analyze pulito;
  - 687 passati; 1 fallito per ambiente (server_trust_test vuole openssl, che su questo PC manca).
- PRODUZIONE:
  - server f8976557f123 (rfc/113), pianificatore claude;
  - client v0.1.0-b4601 (Latest, daylex-client main 03112ae, PR #7). La b4402 si aggiorna da sola.
  - `release_check.py --host trainer --hold released` dà tutto ok.
- Ritorno del codice: /opt/daylex/api-backups/daylex_server.20261210T012247Z. È il server 33108f4f9300, che
  importava bounded_planner: ora è tolto dal venv. Per tornare indietro:
  - reinstallare bounded_planner, oppure usare lo snapshot `dicembre-rilascio` con `bash snapshot.sh restore`;
  - il vecchio pyproject richiede bounded-planner.
- Moduli sullo shelf `D:\@modules` (rfc/112):
  - agent_providers 0.5.0, rilasciato, nel lock e sull'host;
  - page_ocr 0.6.1; doc_extract 0.11.1;
  - bounded_planner 0.5.1 resta sullo shelf, ma è fuori da Daylex e dall'host.
  - Prima di toccare lo shelf, leggere il suo AGENTS.md: commit per percorso.

## rfc/113: come funziona (`read_doc("rfc/113")`)
- Con `PLANNER_PROVIDER=claude`, app.py manda il turno a `agent/conductor.py`:
  - Claude (worker daylex-planner@, socket a righe) riceve il messaggio e la cronologia come scritti, senza i turni
    `card`;
  - i materiali gli arrivano come variabili, gli strumenti dal catalogo (`agent/catalog.py`, unica definizione);
  - gli strumenti WORK sono leggi, scrivi_documento e modifica_documento: ognuno è una corsa del 9B con `_task` e il
    compito scritto da Claude, mai il messaggio dell'avvocato (test_conductor.py);
  - le azioni APP vanno all'app come `tool_call`: nuovo_documento, mostra, apri_browser, vai_a_pagina;
    `esporta` diventa export_pdf o export_file.
- I risultati tornano a Claude come esiti composti dal server, con i nomi `{RISPOSTA_n}`, `{NOTA_n}` e `valori`. I
  valori vanno all'app con l'evento `variables` (protocollo 2) e si salvano nella nota del fascicolo.
- Un compito READ è sola lettura (gate). In locale il 9B legge la richiesta e le schede unite (`context.joined_cards`).
- Client:
  - AgentTurn.card;
  - SessionState.values, salvato nel file della chat;
  - `withValues` sostituisce le variabili alla vista e nella copia;
  - azioni in domain/assistant_actions.dart, eseguite da ThreadToolHost.

## Fragile / da sapere
- Il rollout solo-codice (rollout-api.sh) non aggiorna /opt/daylex/api/pyproject.toml. Se una release cambia le
  dipendenze, installarlo lì e `uv pip install --no-deps /opt/daylex/api` (vedi lessons 10-12).
- La ripetizione a coppia (`Pair.reruns`, `RunState.rerun`, `checks.restoring`) non scatta più: decidere se
  riattivarla per i compiti o toglierla.
- Le azioni nell'app vanno provate nell'app reale con b4601: pannello, browser, documento nuovo poi scrittura.
- Le variabili e i loro valori:
  - i valori sono salvati in chiaro nel file della chat, mentre la regola 7 dice «encrypted»: aperto;
  - la risposta finale di Claude arriva intera, non in streaming.
- Strumenti:
  - uno script Python con `\\n` va scritto con Write, non con un heredoc Bash;
  - Flutter dà «Invalid SDK hash»: cancellare `src/client/app/.dart_tool/hooks_runner`;
  - test mirati sul trainer: si può riusare `check.ON_HOST` con `pytest <file> -k`, in una cartella /tmp propria.
- Il fixture di una diffida deve contenere «Spett.le» e «1219».

## Release del client (procedura)
1. Riscrivere src/client/release-notes.md: righe «- », da 1 a 12, al massimo 220 caratteri. Validare con
   scripts/release_notes.py `read()`.
2. Fare il commit di PR con `git commit-tree HEAD:src/client -p <main del client>`, poi il push su un ramo e la PR.
3. Con la CI verde, il fast-forward di main È la release: solo con OK dell'utente.
- Il numero di build è 100 + run_number×100 + attempt.
- Se una build resta «job not acquired»: `gh run rerun <run> --failed`.

## Deploy del server (procedura usata il 10-12)
1. In una cartella /tmp propria sull'host, con SHA256SUMS: `git archive HEAD:src/server daylex_server`; i moduli
   cambiati presi da `vendorable.py export .` (rsync in /opt/daylex/modules, poi `uv pip install --no-deps`);
   le unità cambiate in /etc/systemd/system, con daemon-reload.
2. `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`.
3. Il probe: `cd /opt/daylex/api && venv/bin/python -c 'asyncio.run(conductor.probe("/run/daylex-planner.sock"))'`.
4. `python scripts/release_check.py --host trainer --hold released`; poi rimuovere la cartella /tmp.

## Aperto
- La prova nell'app reale di rfc/113.
- Decidere della ripetizione a coppia.
- Il ripiego reply_provenance, sotto Claude, con i compiti.
- Audit visivo del client (in pausa), worktree `.claude/worktrees/client-audit`: il test della galleria non compila,
  il tema va allineato.
- rfc/064 Consequences:
  - un solo produttore della libreria;
  - le unità messe a mano;
  - il ragionamento delle letture;
  - l'attribuzione;
  - la LoRA a 64k.

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d, che scadono l'08-01-2027.
- api.env del repo:
  - LEAN_HARNESS=on, PLANNER_PROVIDER=local (sovrascritto da owner-planner.env);
  - LEGAL_QUERY_PLANNING=on, TARGETED_REPAIR=on, SEMANTIC_AUDIT_MODE=off, TABLE_FILL=on.
- Unità:
  - attive: api, llm, ocr, ocr-model, priority, grammar, retrieval, planner.socket;
  - api e llm sono disabled al boot: dopo un riavvio serve `daylex on`;
  - la voce è spenta (/etc/daylex/disable-gemma-voice).
- MANUTENZIONE ANCORA ATTIVA, con 2 esenzioni. Chiuderla solo con OK esplicito. Un nuovo account di prova va aggiunto
  alle esenzioni.
- Snapshot in /srv/daylex/snapshots/{novembre,dicembre,dicembre-rilascio}, da ripristinare con
  `bash snapshot.sh restore NOME` da una copia fuori da /opt/daylex.
- Libreria: va rigenerata prima dell'08-01-2027 (pipeline /opt/daylex/ingestion/t04-20261209), poi va aggiornato
  `RETRIEVAL_INDEX` e riavviato daylex-retrieval.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*.
- experiments/*/ (solo lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit.
- I job GPU di chatstory; /tmp/daylex-neg-* e /tmp/daylex-qseries-code non sono nostri.

## Vincoli
- Mai leggere /etc/daylex/*.env (solo l'hash). Solo dati sintetici. Niente notifiche push.
- Mai leggere i documenti o il contenuto delle corse dell'utente: solo metriche.
- GPU solo via `sudo -n systemd-run --unit=daylex-… --uid=trainer --nice=19`. Ogni corsa ha la sua cartella /tmp,
  rimossa alla fine, e non lascia processi.
- Niente apt o /etc senza OK. Mai modificare uno script in esecuzione.
- Test solo sul trainer. Flutter solo in locale, a priorità BelowNormal.
- Commit per percorso dopo il verde, con Co-Authored-By di Claude Opus 5.5 (1M context), solo su richiesta.
- Produzione: deploy, apertura agli utenti e modifiche ai servizi solo con OK esplicito.
- All'utente in italiano e in breve, con gli orari in ora italiana (UTC+1).
