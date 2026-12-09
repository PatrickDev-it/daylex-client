# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (09-12, 21:55 ora italiana)
- Daylex master a 30a6fe4 (+ il commit di memoria), verde su `python check.py --host trainer`: server 1913, moduli 392,
  tripwire 0. Nessun push di Daylex. .sinapsi va in un commit `sinapsi: memory of ...` a parte.
- Client in produzione: v0.1.0-b4402 (Latest, 09-12 21:53). Il main di daylex-client è 5fd2404, con lo stesso albero
  di src/client di master. PR #6 è merged e il ramo fix-updater-window resta sul remoto.
  - Il commit di PR viene da `git commit-tree HEAD:src/client -p <main del client>`, poi push su un ramo e PR
    (qualifica senza pubblicare); il fast-forward di main È la release, solo con OK dell'utente.
  - Prima di ogni release, riscrivere src/client/release-notes.md: le righe «- » (1-12, ≤220 caratteri) sono quelle
    che l'utente vede. Validarle con scripts/release_notes.py `read()`.
  - Il numero di build è 100 + run_number×100 + attempt (run 43, tentativo 1 → b4402).
  - La build macOS della CI a volte non trova un runner («job not acquired»): `gh run rerun <run> --failed`. Su main
    lo fa anche il workflow «Recover delivery after infrastructure failures».
- Server in produzione: sorgente 33108f4f9300 (= master fc03d6b per src/server), rollout del 09-12 13:36 UTC,
  `release_check --hold released` tutto ok. Backup precedente: /opt/daylex/api-backups/daylex_server.20261209T133627Z.
- Moduli sullo shelf `D:\@modules` (rfc/112): agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1,
  doc_extract 0.11.1. Prima di toccare lo shelf leggere il suo AGENTS.md: commit per percorso, mai riscrivere la storia.
  Togliere un worktree: prima rimuovere le junction in modules/ (Directory.Delete non ricorsivo), poi
  `git worktree remove`.
- AGENTS.md:
  - «Project phase»: solo prestazioni e affidabilità, testi brevi, niente leggi o costi;
  - il pianificatore usa l'abbonamento del titolare per OGNI account (`all-authenticated`). Mai restringerlo;
  - «Who sees what»: Opus orchestra sempre, i documenti restano sul server. La regola 7 (variabili che l'app
    renderizza) richiede prima una RFC (`new_doc`).

## Updater Windows (09-12, 7aae513, rilasciato in b4402)
- Causa sull'immagine runner 20261207: in Windows PowerShell 5.1 il primo cmdlet del modulo Utility (ConvertFrom-Json,
  Get-Date, Get-FileHash) carica il modulo, 0,7-4 s a freddo.
  - La finestra lo pagava prima del suo `splash-ready` (attesa dell'app: 4 s).
  - L'installer lo pagava prima del suo `ready` (attesa: 10 s).
- Ora:
  - splash.txt con i campi separati da NUL; `ready` scritto prima della prima nota; `Note` con `[DateTime]::Now`;
  - attese `_installerWait` 30 s e `_splashWait` 10 s, un solo helper `_appears`.
- L'installer che gira in un aggiornamento è quello della versione GIÀ installata. Quindi b3702 → b4402 usa ancora il
  vecchio codice e la riparazione vale dagli aggiornamenti successivi a b4402. Se un utente su una macchina lenta
  segnala un aggiornamento a b4402 senza finestra o non riuscito, è questa la causa: riavviando l'app si riprova.
- La finestra parte DOPO l'installer, di proposito: insieme i due PowerShell a freddo si rallentano (3-14 s).
- Get-FileHash ed Expand-Archive restano nell'installer: vengono dopo il segnale di pronto e allungano solo
  l'installazione. Se servisse accorciare la pausa tra le due app, sostituirli con .NET (SHA256, ZipFile) misurando.
- Il test (scripts/test-windows-updater.ps1) fallisce anche quando l'app ha rinunciato alla finestra
  (install.log contiene «update window»).
- La 20261207 arriva su `windows-latest` in qualche esecuzione su dieci. Nel log la versione dell'immagine è la
  seconda riga `Version:`.

## Aperto
- Ripiego su reply_provenance: «La penale prevista nel contratto è manifestamente eccessiva?» una volta è fallita
  due volte in riparazione e si è chiusa in errore. Da riprodurre su un'API di prova (va ricreata: la cartella
  /tmp/daylex-debug-20261209 è stata rimossa; l'unità richiede `-p SupplementaryGroups=daylex-planning`).
- Audit visivo del client (in pausa), nel worktree `.claude/worktrees/client-audit`:
  - il test della galleria non compila (`List<Override>`);
  - allineare il tema: accento focus/link chiaro `#087E82`, primario di card e aggiornamenti `actionGreen`, niente
    ombre.
- rfc/064 Consequences:
  - un solo produttore della libreria;
  - unità e drop-in messi a mano, che install.sh non installa;
  - Opus orchestratore (prima la RFC);
  - ragionamento delle letture, controllo di attribuzione, LoRA a 64k, copia della LoRA fuori dall'host.

## PRODUZIONE (rfc/064 ACCEPTED, rilasciata il 09-12)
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
- Ritorno: snapshot `/srv/daylex/snapshots/{novembre,dicembre,dicembre-rilascio}`, ripristino con
  `bash snapshot.sh restore NOME` da una copia fuori da /opt/daylex («dicembre-rilascio» ha la sorgente 0d26dfffee29).
- Deploy dell'API: tarball `git archive HEAD:src/server daylex_server`, poi
  `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>`, che ha il rollback automatico, poi
  `python scripts/release_check.py --host trainer --hold released`.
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
- Test solo sul trainer; Flutter (anche i test web con Chrome via scripts/test-web.py) solo in locale a priorità
  BelowNormal.
- Commit per percorso dopo il verde, con Co-Authored-By di Claude Opus 5.5 (1M context).
- Produzione: deploy, apertura agli utenti e modifiche ai servizi solo con OK esplicito.
- All'utente in italiano e in breve, orari in ora italiana (UTC+1).
