# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (09-12, 13:30 ora italiana)
- Daylex master a 379ea74, verde su `python check.py --host trainer`: server 1879, doc_extract 392, tripwire 0.
  Nessun push di Daylex. .sinapsi va in un commit `sinapsi: memory of ...` a parte.
- Moduli sullo shelf `D:\@modules` (rfc/112): agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1,
  doc_extract 0.11.1. Prima di toccare lo shelf leggere il suo AGENTS.md: commit per percorso, mai riscrivere la storia.
- AGENTS.md:
  - «Project phase»: solo prestazioni e affidabilità, testi brevi, niente leggi o costi;
  - il pianificatore usa l'abbonamento del titolare per OGNI account (`all-authenticated`): il titolare crea account
    di prova, un dispositivo ciascuno, su PC diversi. Mai restringerlo;
  - «Who sees what»: Opus orchestra sempre, i documenti restano sul server.

## PRODUZIONE RILASCIATA (09-12, 12:27 UTC): rfc/064 ACCEPTED
- Sul trainer:
  - 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU (4 GB);
  - libreria legale 41df681d (scade l'08-01-2027) e indice dense 41df681d;
  - sorgente API 0d26dfffee29 = HEAD; pianificatore claude.
- Unità:
  - attive: api, llm, ocr, ocr-model, priority, grammar, retrieval;
  - api e llm disabled al boot come vuole la composizione: dopo un riavvio dell'host serve `daylex on`;
  - la voce è spenta dal flag `/etc/daylex/disable-gemma-voice` (scelta dell'utente).
- MANUTENZIONE ANCORA ATTIVA con le sue 2 esenzioni: entra solo chi è esentato.
  - Chiuderla (`daylex-maintenance off`) apre agli altri: SOLO con OK esplicito.
  - Un nuovo account di prova va aggiunto alle esenzioni (`maintenance.sh on MESSAGGIO ESENTI...` riscrive l'elenco),
    oppure si chiude la manutenzione.
- GPU: mentre Daylex è acceso, priority mette in pausa il worker TTS `tts.jobqueue worker --lane gpu`;
  `daylex off` lo riprende.
- `release_check --hold released`: source, venvs, units, files e hold tutti ok.
- Ritorno: snapshot `/srv/daylex/snapshots/{novembre,dicembre,dicembre-rilascio}` (solo root), con
  `bash snapshot.sh restore NOME` da una copia fuori da /opt/daylex. «dicembre» ha la libreria vecchia: usare
  «dicembre-rilascio». Gli snapshot non si sovrascrivono mai.
- Backup:
  - unità della retrieval di novembre in /srv/daylex/retired/retrieval-unit-20261209;
  - sorgente API precedente in /opt/daylex/api-backups/daylex_server.20261209T122717Z;
  - libreria -FreshLegal in /opt/daylex/ingestion/t04-20261209/published/.

## Libreria legale
- Stato della pipeline in /opt/daylex/ingestion/t04-20261209; in `kept/` piano, history-plan, script, cache degli
  embedding e confronto con novembre (hybrid e temporal).
- La prossima generazione va fatta prima dell'08-01-2027: stessa catena (build.sh in kept/), poi:
  - publish, bias e indice;
  - `RETRIEVAL_INDEX` in deploy/common.env e in /etc;
  - `systemctl restart daylex-retrieval` (install.sh non la riavvia).
- I casi gold caucus-v2.3 sono solo sull'host: /opt/daylex/retrieval/src/evals/fixtures.

## Aperto (rfc/064 Consequences)
- Un solo produttore della libreria (bootstrap e -FreshLegal dalla pipeline, piano storico nel repo).
- Unità e drop-in messi a mano (retrieval, voce, 80-admin, 95-owner-planner): il release check li confronta, ma
  install.sh non li installa.
- Opus orchestratore secondo AGENTS.md (prima la RFC).
- Ragionamento delle letture, controllo di attribuzione, LoRA a 64k, copia della LoRA fuori dall'host.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*.
- experiments/*/ (solo lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit.
- I job GPU di chatstory; /tmp/daylex-neg-* e /tmp/daylex-qseries-code non sono nostri.

## Vincoli
- Mai leggere /etc/daylex/*.env (solo l'hash). Solo dati sintetici. Niente notifiche push.
- GPU solo via `sudo -n systemd-run --unit=daylex-… --uid=trainer --nice=19`.
- Corse nella propria cartella /tmp, rimossa alla fine. Il journal delle unità di sistema si legge con `sudo -n journalctl`.
- Niente apt o /etc senza OK. Mai modificare uno script in esecuzione.
- ssh `trainer`, un solo stdin per chiamata. Script shell mai scritti con Python su Windows (CRLF).
- Test solo sul trainer. Commit per percorso dopo il verde, con Co-Authored-By di Claude Opus 5.5 (1M context).
- Produzione: deploy, apertura agli utenti e modifiche ai servizi solo con OK esplicito.
- All'utente in italiano e in breve, orari in ora italiana (UTC+1).
