# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (09-12, pomeriggio)
- Daylex master a f0db673, verde su `python check.py --host trainer`. Nessun push di Daylex.
- .sinapsi ha modifiche: vanno in un commit `sinapsi: memory of ...` a parte.
- Moduli sullo shelf `D:\@modules` (rfc/112): agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1,
  doc_extract 0.11.1. Prima di toccare lo shelf leggere il suo AGENTS.md: commit per percorso, mai riscrivere la storia.
- AGENTS.md (bb1c0bd): «Project phase» (solo prestazioni e affidabilità, testi brevi, niente leggi o costi) e
  «Who sees what» (Opus orchestra sempre; documenti e valori letti restano sul server; Claude scrive con
  variabili che l'app rende). Il codice di oggi è più stretto (rfc/056): serve prima la RFC.

## Lista data all'utente: un punto alla volta, end_task e resoconto breve in italiano
1. FATTO: rfc/074 B (OCR sulla GPU).
2. FATTO: 4 × 65536, KV q4_0.
3. FATTO: decisioni di rfc/064 §4 e libreria legale di dicembre installata.
4. FATTO: deploy, misure, ritorno provato.
- PROSSIMO: il rilascio (rfc/064 §3), SOLO con OK esplicito dell'utente. Aprire agli utenti richiede un OK a parte.

## Host trainer (dietro la sospensione)
- Installato: la release di dicembre (sorgente 0b5f0c03e5ce, build 15fcfc7, 4 × 65536, OCR B 4 GB).
- Libreria legale 41df681d (built_at 09-12, scade l'08-01-2027): 127 atti, 21.423 articoli, 0 lacune.
  - Stato della pipeline: /opt/daylex/ingestion/t04-20261209; in `kept/` piano, script, cache degli embedding
    e risultati del confronto; la libreria precedente (-FreshLegal) in `published/`.
  - Indice: /opt/daylex/retrieval/generations/41df681d…; /etc/daylex/common.env = repo f0db673.
- Sospensione: `/etc/daylex/production-hold.json` più drop-in su api e llm; manutenzione con 2 esenzioni.
- Unità ferme: api, llm, ocr, ocr-model, priority, grammar, retrieval. Attive: tuning, planner.socket,
  backup.timer, watchdog.timer.
- release_check --hold held:
  - venv e hold ok;
  - FAIL source, solo per `legal/build.py` (e202574, non usato dall'API): al rilascio `rollout-api.sh`;
  - FAIL units: grammar e retrieval sono disabled; si accendono al rilascio.
- Ritorno: `/srv/daylex/snapshots/{novembre,dicembre}` con `bash snapshot.sh restore NOME`. Lo snapshot «dicembre» ha
  ancora la libreria -FreshLegal.

## Rilascio (rfc/064 §3, solo con OK)
1. Sorgente a HEAD (`rollout-api.sh`).
2. `PLANNER_OWNER_DEVICE` da `all-authenticated` a `host-only`, o all'account del titolare.
3. Togliere la sospensione: rm del file e dei drop-in `90-daylex-production-hold.conf`, poi
   `systemctl enable daylex-api daylex-llm` e `systemctl enable --now daylex-grammar daylex-retrieval`.
4. `daylex on`, app con embedded_browser, manutenzione chiusa con le esenzioni intatte.
5. Rifare `snapshot.sh save dicembre` dopo il rilascio, perché quello di oggi ha la libreria vecchia.

## Aperto, dopo il rilascio (rfc/064 Consequences)
- Un solo produttore della libreria: bootstrap e -FreshLegal dalla pipeline, piano storico nel repo
  (oggi solo in t04/kept/history-plan.json).
- Una nuova generazione prima dell'08-01-2027.
- Opus orchestratore secondo AGENTS.md (RFC prima del codice).
- Ragionamento delle letture, controllo di attribuzione, LoRA a 64k, copia della LoRA fuori dall'host.
- I casi gold `caucus-v2.3` non sono nel repo: esistono solo sull'host (/opt/daylex/retrieval/src/evals/fixtures).

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*.
- experiments/*/ (solo lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit.
- I job GPU di chatstory; /tmp/daylex-neg-* e /tmp/daylex-qseries-code non sono nostri.

## Vincoli
- Mai leggere /etc/daylex/*.env (solo l'hash, se serve).
- Solo dati sintetici. Niente notifiche push.
- GPU solo via `sudo -n systemd-run --unit=daylex-… --uid=trainer --nice=19`.
- Ogni corsa in una cartella /tmp propria, rimossa alla fine, senza processi lasciati in giro.
- Niente apt o /etc senza OK. Mai modificare uno script in esecuzione.
- ssh `trainer`, mai due stdin nella stessa chiamata. Script shell mai scritti con Python su Windows (CRLF).
- Test solo sul trainer. Commit per percorso dopo il verde, con Co-Authored-By di Claude Opus 5.5 (1M context).
- Download di binari non pinnati sull'host: rifiutati, non riprovare.
- All'utente in italiano e in breve, orari in ora italiana (UTC+1).
