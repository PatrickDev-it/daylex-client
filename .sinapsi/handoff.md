# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (09-12, 14:35 ora italiana)
- Daylex master a fc03d6b, verde su `python check.py --host trainer`: server 1913, doc_extract 392, tripwire 0.
  Nessun push di Daylex. .sinapsi va in un commit `sinapsi: memory of ...` a parte.
- NON IN PRODUZIONE, in attesa dell'OK dell'utente:
  - server: 1486c9c e fc03d6b;
  - client: ff72db8 (scheda «Risposta» aperta).
  In produzione gira ancora la sorgente API 0d26dfffee29 (= 379ea74).
- Deploy del server: tarball `git archive` di HEAD, poi `bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`
  e /health, come in scratchpad/release/release2.sh.
- Release del client: con la pipeline daylex-client (mirror di src/client), solo con OK.
- Moduli sullo shelf `D:\@modules` (rfc/112): agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1,
  doc_extract 0.11.1. Prima di toccare lo shelf leggere il suo AGENTS.md: commit per percorso, mai riscrivere la storia.
  Togliere un worktree: prima rimuovere le junction in modules/ (Directory.Delete non ricorsivo), poi
  `git worktree remove`.
- AGENTS.md:
  - «Project phase»: solo prestazioni e affidabilità, testi brevi, niente leggi o costi;
  - il pianificatore usa l'abbonamento del titolare per OGNI account (`all-authenticated`). Mai restringerlo;
  - «Who sees what»: Opus orchestra sempre, i documenti restano sul server. La regola 7 (variabili che l'app
    renderizza) richiede prima una RFC (`new_doc`).

## Prova su Mac del 09-12: cosa è stato corretto (su master, non rilasciato)
- Scheda dei risultati chiusa → si mostra aperta come «Risposta» (client), ricevute riformulate.
- Lettura/export con niente di aperto → cancello NOTHING_OPEN (prima di READ_ONLY) e risposta immediata in chat.
- Modifica ripetuta senza cambiamenti in modalità ibrida → chiusa per inattività (MAX_IDLE_STEPS).
- Domande scritte nella memoria → `workflow.matter_question` e `_SHOW`, usate da `read_only`, cioè dall'unica
  definizione che serve admission, prepare, runs e il cancello READ_ONLY.
- Sonda: 0/7 scritture (prima 5/7), pianificatore claude su tutte.

## Aperto
- Ripiego su reply_provenance: «La penale prevista nel contratto è manifestamente eccessiva?» una volta è fallita
  due volte in riparazione e si è chiusa in errore, perdendo la risposta. Da riprodurre sull'API di prova.
- Audit visivo del client (in pausa), nel worktree `.claude/worktrees/client-audit`:
  - il test della galleria non compila (`List<Override>`);
  - allineare il tema: accento focus/link chiaro `#087E82`, primario di card e aggiornamenti `actionGreen`, niente
    ombre.
- API di prova: unità `daylex-debug-evalapi` FERMATA. La cartella /tmp/daylex-debug-20261209 (783M: tree, venv,
  evalapi.py, questions*.py, evalrun) resta solo fino alla verifica del deploy, poi va rimossa.
  - Riavvio: `sudo -n systemd-run --unit=daylex-debug-evalapi --uid=trainer --nice=19
    -p SupplementaryGroups=daylex-planning --working-directory=$d -E PYTHONPATH=$d/tree/src/server -E HOME=$d/tmp
    -E XDG_CACHE_HOME=$d/cache -E PYTHONDONTWRITEBYTECODE=1 $d/venv/bin/python $d/evalapi.py
    $d/tree/src/server/deploy $d/evalrun 8795`.
  - Senza il gruppo il pianificatore cade su transport.
  - Le metriche del pianificatore sono in `preflight` di runs.jsonl: plannerMs, plannerActions, plannerFallback.
  - Le prove non si lanciano mentre l'utente prova: prima controllare il journal di daylex-api.
- rfc/064 Consequences:
  - un solo produttore della libreria;
  - unità e drop-in messi a mano, che install.sh non installa;
  - Opus orchestratore (prima la RFC);
  - ragionamento delle letture, controllo di attribuzione, LoRA a 64k, copia della LoRA fuori dall'host.

## PRODUZIONE (rilasciata il 09-12, 12:27 UTC, rfc/064 ACCEPTED)
- Sul trainer:
  - 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU;
  - libreria legale e indice 41df681d (scadono l'08-01-2027);
  - pianificatore claude.
- Unità:
  - attive: api, llm, ocr, ocr-model, priority, grammar, retrieval;
  - api e llm disabled al boot: dopo un riavvio dell'host serve `daylex on`;
  - la voce è spenta da `/etc/daylex/disable-gemma-voice`.
- MANUTENZIONE ANCORA ATTIVA con 2 esenzioni. Chiuderla (`daylex-maintenance off`) solo con OK esplicito. Un nuovo
  account di prova va aggiunto alle esenzioni (`maintenance.sh on MESSAGGIO ESENTI...`).
- Mentre Daylex è acceso, priority mette in pausa il worker TTS sulla GPU; `daylex off` lo riprende.
- Ritorno:
  - snapshot `/srv/daylex/snapshots/{novembre,dicembre,dicembre-rilascio}`, ripristino con
    `bash snapshot.sh restore NOME` da una copia fuori da /opt/daylex. Usare «dicembre-rilascio»;
  - sorgente API precedente in /opt/daylex/api-backups/daylex_server.20261209T122717Z.
- Libreria: pipeline in /opt/daylex/ingestion/t04-20261209 (kept/build.sh). La prossima generazione va fatta prima
  dell'08-01-2027. Poi:
  - `RETRIEVAL_INDEX` in deploy/common.env e in /etc;
  - `systemctl restart daylex-retrieval`.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*.
- experiments/*/ (solo lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit.
- I job GPU di chatstory; /tmp/daylex-neg-* e /tmp/daylex-qseries-code non sono nostri.

## Vincoli
- Mai leggere /etc/daylex/*.env (solo l'hash). Solo dati sintetici. Niente notifiche push.
- Mai leggere i documenti o il contenuto delle corse dell'utente: solo metriche.
- GPU solo via `sudo -n systemd-run --unit=daylex-… --uid=trainer --nice=19`.
- Corse nella propria cartella /tmp, rimossa alla fine, nessun processo lasciato attivo.
- Niente apt o /etc senza OK. Mai modificare uno script in esecuzione.
- ssh `trainer`, un solo stdin per chiamata. Script shell mai scritti con Python su Windows (CRLF).
- Test solo sul trainer; Flutter solo in locale a priorità BelowNormal.
- Commit per percorso dopo il verde, con Co-Authored-By di Claude Opus 5.5 (1M context).
- Produzione: deploy, apertura agli utenti e modifiche ai servizi solo con OK esplicito.
- All'utente in italiano e in breve, orari in ora italiana (UTC+1).
