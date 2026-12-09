# RFC 064 — Rilascio LTS: il 9B verticalizzato sul server snello, con i moduli e la ricerca per tema

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**
> L'unica RFC di rilascio viva: raccoglie rfc/061-063 (archiviate il 07-12) e il deploy di rfc/074 (scelta B,
> 08-12). Rilasciata il 09-12 alle 12:27 UTC con l'OK dell'utente: sospensione tolta, Daylex acceso, manutenzione
> ancora attiva con le sue esenzioni (aprire agli altri richiede un OK a parte).

## Release criterion
- **9B**: llama-server della build `host.env` `LLAMA_COMMIT` 15fcfc7, l'unica dell'host (9B e OCR), compilata
  con `cuda-nvml-dev-13-4`. Qwen3.5-9B Q4_K_M con `--lora` daylex-v1, percorso e sha256 in `llm.env`.
  4 slot × 65536 token, KV q4_0, `--cache-ram 8192`, ubatch 512. `LEAN_HARNESS=on` in `api.env`.
- **OCR** (rfc/074 B): MiniCPM-OCR e layout PP-DocLayoutV4 sulla GPU condivisa, `paddlepaddle-gpu` 3.3.1 cu130
  per URL e hash più 18 pin CUDA nel lock dell'OCR. L'unità apre solo i device NVIDIA; CPU 200%, **4 GB**
  (picco misurato 2,65 GB), 128 task.
- **Libreria legale**: la generazione 41df681d della pipeline (rfc/034-035) e il suo indice dense (§4.1).
- **Pianificatore**: Opus con l'abbonamento del titolare per ogni account (`all-authenticated`, §4.2).
- **Moduli** dallo shelf `D:\@modules` (rfc/112) come in `modules/lock.json`; `composition.py` dice quale venv
  li installa e `scripts/release_check.py` confronta l'host con il commit.
- **App**: `embedded_browser` per `path`; contratti cambiati: scadenze 38 s, `context_tokens` in page_ocr,
  `Read.omitted` e date delle mail in doc_extract.
- **LibreOffice** nel processo dell'API, chiuso alla rete finché la ricerca web è spenta.

## Context
- **Candidato** (07-12, McNemar esatto): held-out 251/256 contro 60 della produzione, sviluppo 244 contro 52,
  run_evals 24 e 24 contro 12 e 12 (`src/reports/docs/modelli-verticalizzati`).
- **Regola di confine** (rfc/063): il server fa una cosa solo se vale per ogni modello e si verifica senza
  interpretare la richiesta.
- **Contesto per un utente** (09-12, `src/reports/docs/contesto-9b-2026-12-08`): dato puntuale fino a 64k,
  collegamenti oltre 8k no; q4_0 = f16 fino a 64k; la LoRA legge peggio oltre 8k; sbaglia attribuzione più che
  inventare. Da qui 65536 per slot.
- **OCR sulla GPU** (rfc/074): 53 file/min con il layout su GPU; l'utente accetta un 9B più lento se l'attività
  finisce prima con la stessa accuratezza.
- **Chi vede cosa** (09-12, AGENTS.md): Opus orchestra sempre; documenti e valori letti restano sul server.

## Proposal
### 1. Nel repository — fatto (09-12)
- c5a2f50: env, unità, lock dell'OCR, `deploy/snapshot.sh save|restore NOME` (copia esatta dell'installato,
  solo root; mai la sospensione né i dati).
- Difetti trovati dalla finestra, ciascuno con il suo test e `check.py --host trainer` verde:
  - 74732f8: `nvml.h` per 15fcfc7; `LEAN_HARNESS` mancava (sarebbe partito il server completo, non il misurato);
  - 10dcd0e: un bias ricostruito da solo fermava ogni rilascio a «legal sources» (difetto dall'inizio);
  - cc2cd32: il release check non leggeva il pin per URL; il venv dell'API (21-11) si teneva pip;
  - 19285fe: worker OCR a 4 GB;
  - e202574: gli articoli che Normattiva non dà al primo giro si richiedono dopo una pausa (2 giri);
  - f0db673: `RETRIEVAL_INDEX` = 41df681d; il test controlla la forma, non il valore;
  - release check: unità e drop-in dell'host confrontati byte per byte con deploy/; un'unità spenta dalla sua
    condizione (la voce) non è deriva; i due drop-in dell'API fatti a mano (`80-admin`, `95-owner-planner`) in deploy/.

### 2. Sull'host — prova (09-12; sospensione tolta solo per la prova, manutenzione senza esenzioni)
1. Unità una tantum copiate in `/srv/daylex/retired/units-20261209` e rimosse; riavvio su 7.0.0-48.
2. `snapshot.sh save novembre` (5d72f152bf6e): 1,7 GB.
3. `rebuild.ps1 -HostName trainer -FreshLegal`, poi senza: installazione completa, smoke 503 (manutenzione).
4. Verifiche:
   - VRAM 12,99 GB a riposo, 13,43 GB al massimo con due fascicoli scansionati e durante run_evals;
   - worker OCR: 0 riavvii, picco 2,65 GB (88% dei 3 GB di prima) e 21 task;
   - run_evals sull'API isolata, libreria di novembre, ricerca dense/rrf: **24 e 22** contro 24 a 4 × 32768.
     Falliscono sempre `crea_diffida` e `relazione_anonimizza`, come nel candidato;
   - fascicolo_e2e, 2 conversazioni: 24/42. L'atto fallisce sempre: senza l'app nessun editor conferma la bozza.
5. `save dicembre` (7,5 GB) → `restore novembre` → `restore dicembre` (health identica, OCR ok).
- Effetti collaterali: il riavvio ha svuotato `/tmp/daylex-neg-yCSum2` e `/tmp/daylex-qseries-code`;
  l'autoremove ha tolto `libnss3-tools`; la voce è stata riscaricata (3,1 GB); `daylex-tuning` è abilitato.

### 3. Rilascio — fatto (09-12, 12:24-12:28 UTC)
1. Sospensione tolta (file e drop-in), grammar e retrieval `enable --now`. API e 9B restano `disabled` come
   vuole la composizione: dopo un riavvio dell'host si lancia `daylex on`.
2. Retrieval: l'unità messa a mano a novembre fissava l'indice in due drop-in (`40-rfc034`, `41-rfc035`) e
   ignorava `RETRIEVAL_INDEX`; sostituita da quella di deploy/ (vecchie in `/srv/daylex/retired/retrieval-unit-20261209`).
   Serve 41df681d, 43.151 chunk.
3. `daylex on`: il servizio di priorità mette in pausa il worker GPU della coda TTS (`priority.env`) finché
   Daylex è acceso; lo riprende `daylex off`.
4. `rollout-api.sh` a HEAD: health `source` 0d26dfffee29, `plannerProvider` claude; dense e rrf non degradate.
5. `snapshot.sh save dicembre-rilascio`. Ritorno: `restore novembre` (o `dicembre-rilascio`).
- `release_check --hold released`: tutto ok tranne la voce, spenta dal flag (prima della correzione del check).

### 4. Decisioni dell'utente (09-12)
1. **Libreria legale: generazione nuova dalla pipeline, installata.**
   - Catena di novembre su fonti del 09-12: base `legal.build --download`; job dei 16 atti di `ACQUISITIONS`,
     dei 188 storici di 90ee56df (dal suo `sources.json`) e dei 23 di t03-20261104; `pipeline stage`.
   - 41df681d: 127 atti, 21.423 articoli, 5.126 pronunce, 0 lacune, 210 versioni temporali (novembre 2942c80d:
     127, 21.388, 5.099, 0, 211). Bias come l'installato; indice 43.151 chunk (novembre 42.972).
   - Recupero sui 132 casi gold (`hybrid_benchmark`), novembre → dicembre: rerank r@8 0,735 → 0,727 (un caso
     dal 7° al 9° posto), MRR@8 0,513 → 0,518; dense e rrf identici. Temporale 1200/1200 per entrambe.
   - Stato in `/opt/daylex/ingestion/t04-20261209`, con piano, cache degli embedding e risultati in `kept/`;
     la libreria precedente (-FreshLegal) in `published/`.
2. **Pianificatore**: l'abbonamento del titolare per ogni account (`all-authenticated`). Il titolare crea account
   di prova, un dispositivo ciascuno, su PC diversi: emula la produzione vera (AGENTS.md).
3. **Schema dei metadati per Opus**: lo sostituisce la regola di AGENTS.md; diventa la RFC di quello schema.
4. **Voce Gemma**: resta spenta dal flag dell'host.

## Alternatives
- **Server completo**: la LoRA lì fa 248 contro 244, ma tiene in vita le regole che leggono la richiesta.
- **OCR sulla CPU (rfc/074 A)**: il 9B non rallenta, ma l'attività finisce dopo.
- **Ritorno ricostruendo novembre da sorgente**: 5d72f152bf6e non è un commit; la copia è l'unico ritorno esatto.
- **1 × 262144**: oltre 64k il 9B non legge in modo affidabile.
- **Libreria di novembre oltre i 30 giorni**: scartata dall'utente.

## Decision
Accettata e rilasciata il 09-12. Resta aperta l'apertura agli altri utenti (chiusura della manutenzione, OK a parte).

## Consequences
- Un solo ramo, `master`, e una sola RFC di rilascio.
- Il ritorno è una copia esatta: `novembre` e `dicembre-rilascio` in `/srv/daylex/snapshots`.
- La libreria scade il 08-01-2027 (30 giorni da `built_at`): prima, una nuova generazione dallo stato t04.
- Dopo il rilascio, ciascuna con il suo RFC e una misura con `run_evals`:
  1. un solo produttore della libreria legale: bootstrap e `-FreshLegal` passano dalla pipeline con il piano
     storico corretto nel repo, o ogni rebuild dopo 30 giorni riceve una libreria più povera;
  2. ragionamento sulla risposta finale delle letture, con un tetto di 16k;
  3. controllo di attribuzione: un valore citato sta nel documento a cui la risposta lo attribuisce;
  4. LoRA riaddestrata fino a 64k, o spenta per richiesta nelle letture lunghe; fonderla nel GGUF vale −20% di
     decode ma cambia l'eval;
  5. budget del documento aperto (24000 caratteri); precedenza al 9B sulla GPU (leva C di rfc/074);
  6. copia della LoRA fuori dall'host: oggi esiste solo in `/srv/daylex/models/vertical`;
  7. ritiro delle regole di rfc/063 §3; pulizia dei nomi superati (`rename-host.sh`, `paper_agent`,
     `SuccessExitStatus=143` della grammatica); `fascicolo_e2e` con un editor che conferma; prova a 20 utenti;
  8. Opus orchestratore secondo AGENTS.md: strumenti, variabili e rendering nell'app;
  9. unità e drop-in messi a mano (retrieval, voce, i due dell'API) installati da install.sh: oggi il release
     check li vede, ma nessuno script li mette.
