# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (07-12, dopo il riordino LTS)
- Un solo ramo: `master`. Contiene il codice misurato del 9B snello (src32 + doc_extract 0.3.0), i moduli, i
  report, i file di radice dell'utente e la memoria Sinapsi. Nessun push: l'unico remote è `daylex-client`.
  - Il ramo `vert-20261127` è unito e chiuso nel tag `archive/vert-20261127`; nessun worktree secondario.
  - Tag di archivio: `archive/main-checkout-20261207` (istantanea del checkout principale prima dell'allineamento,
    file non tracciati compresi), `archive/main-worktree-20261127` (ex refs/backup), `archive/browser-20261121`,
    `archive/daylex-20261121`, `archive/security-client-20261120` (rami del client mai uniti; il remote ha i suoi).
- Una sola RFC viva: **rfc/064**, il piano di rilascio. RFC 001-063 archiviate (archive/rfc-0008, 0009, 0010);
  ogni chiave `rfc/0NN` si legge ancora con read_doc. La regola di rfc/063 resta in vigore: nessuna nuova regola
  del server che legga la richiesta senza un RFC.
- `python check.py --host trainer` su master (codice di 70a13ca): exit 0. Server 1769 passati e 1 saltato,
  doc_extract 167, agent_providers e bounded_planner OK, ruff, gen_dart, tripwire 0. Flutter non gira sull'host.
- Daylex in manutenzione senza data, con 2 esenzioni.
  - Per cambiare il testo: `deploy/maintenance.sh message "..."` (nuovo su master; tiene le esenzioni e non le
    stampa). La copia in /opt/daylex sulla produzione è vecchia: lì non usare `on`, che azzera le esenzioni.
    Se serve prima del rilascio, eseguire lo script di master in un'unità con gli EnvironmentFiles dell'API.
- Regola dell'utente (03-12): finché Daylex è in manutenzione, ogni prova può fermare daylex-llm senza chiedere.

## Archivio dei modelli verticalizzati (trainer)
- `/srv/daylex/models/vertical`: fuori dagli esperimenti, file 0444 root, `SHA256SUMS` di 76 file.
  - Verifica: `cd /srv/daylex/models/vertical && sudo sha256sum -c --quiet SHA256SUMS`.
- Il catalogo è `src/reports/docs/modelli-verticalizzati/README.md` (copia sull'host come README.md). Per un
  modello nuovo: aggiungerlo qui con dati e ricetta, rigenerare SHA256SUMS (hash in /tmp, `! -name "SHA256SUMS*"`,
  poi `install -m 0444`), aggiornare il catalogo.
- Contenuto:
  - `qwen3.5-9b-daylex-v1`: il candidato. Test 251, dev 244, run_evals 24+24.
  - `qwen3.5-9b-daylex-u32`: peggiore, p=0,02.
  - `gemma-4-12b-daylex-v1`: dev 231.
  - `qwen3.8-27b-daylex-mixed`: respinto da rfc/031.
  - `datasets/`: i due SFT sintetici.
  - `recipe/`: lora.sh, trainx.py, mine.py, i template e la versione di llama.cpp.
- Basi HF per riaddestrare: /srv/daylex/train/hf (Qwen3.5-9B, gemma-4-12B-it-nf4, Spark-X2.5-4B).

## Il confronto che decide (McNemar esatto; queue26 sul dev, queue27 sul test mai visto)
| Configurazione | dev | test | run_evals dev + test | p50 |
|---|---|---|---|---|
| p-9b-prod: produzione, 9B base | 52 | 60 | 12 + 12 | 30 s |
| v-9b-lean32: 9B + v1, server snello | 244 | 251 | 24 + 24 | 24 s |
| v-9b-u32: 9B + u32 | 234 | 240 | 24 + 22 | 21 s |
| wi-f16-32: Inkling scrittore | 247 | 219 | 29 + 28 | 52 s |
| wt-q8-32: Qwen 27B scrittore | 252 | 236 | 25 + 27 | 61 s |
- Come fallisce la produzione: il documento arriva al server e l'editor conferma ogni chiamata, ma l'agente crea
  documenti nuovi (92) o manda il risultato alla scheda privata (170).
- Ciò che manca prima di rilasciare (rfc/064 §1):
  - il confronto per famiglia;
  - scenari realistici oltre i 30 di run_evals (Inkling 57/60 contro 48 del 9B: è un indizio);
  - `relazione_sei_temi` (rfc/062);
  - la prova a 20 utenti.

## Trainer (07-12)
- V=/srv/daylex/experiments/vert-20261127.
  - Restano: src (sorgente usato dalle code), src32 (il candidato), srcprod (produzione 5d72f152bf6e, per
    misurarla con use_source), le cartelle dei risultati q8-*, le code e i loro script.
  - Archiviati: `scratch-20261207.tgz` (.scratch del worktree, sha verificato) e `old-sources-20261207.tgz`
    (src5, src7, src23-31 e le sonde, 5088 voci).
- /dev/shm vuoto: tolti ~17 GB di ambienti OCR del 27-11. Nessuna unità daylex-* fallita: reset-failed sulle 35
  transitorie.
- 80 GB liberi (soglia ~69). Nessuna coda attiva. Attivi daylex-llm, api, ocr, grammar, retrieval, planner.
- needrestart: /etc/needrestart/conf.d/daylex-vert.conf non riavvia le unità ^daylex-vert-.
- Kernel 7.0.0-44 in attesa di riavvio (/var/run/reboot-required): riavviare quando nessuna misura è in corso.

## Prossimi passi
1. L'utente decide quando avviare rfc/064: prima le misure del §1, poi il rilascio di server e app con il suo OK.
2. Insegnanti e LoRA: separare dati ed epoche di u32; un insegnante per famiglia (Inkling non su appunto_nuovo).
3. Prerequisiti fuori dal codice (rfc/064 §3): termini del login condiviso del pianificatore, informativa, schema
   dei metadati per Opus.
4. Riavvio dell'host per il kernel.

## Non toccare
- tts, vms, la cache HF vocale, Qwen3.8-27B-UD-IQ3_XXS, train/hf, gemma-4-E2B, il 9B di produzione, i file Inkling e
  Gemma 26B, /srv/daylex/models/vertical (sola lettura), srcprod, src32.

## Vincoli
- Mai leggere /etc/daylex/*.env. Solo dati sintetici. Spark solo dal codice locale rivisto.
- GPU solo con unità daylex-*. Un solo backup. Mai modificare uno script in esecuzione (solo .new + mv).
- Nessuna notifica push non richiesta. Scrivere solo nel workspace; un worktree nuovo va in .claude/worktrees e si
  rimuove a lavoro unito.
- Test solo con `python check.py --host trainer` o in una cartella /tmp propria sull'host.
- Un ramo condiviso si sposta solo con `git update-ref <ref> <nuovo> <vecchio>`.
