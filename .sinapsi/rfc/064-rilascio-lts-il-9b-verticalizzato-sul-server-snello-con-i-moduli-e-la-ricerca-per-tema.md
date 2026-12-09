# RFC 064 — Rilascio LTS: il 9B verticalizzato sul server snello, con i moduli e la ricerca per tema

> Status: **PROPOSED** · Classification: **LTS REQUIRED**
> L'unica RFC di rilascio viva: raccoglie rfc/061-063 (archiviate il 07-12) e il deploy di rfc/074 (scelta B,
> 08-12). §1 e §2 fatti il 09-12; il rilascio (§3) aspetta la decisione sulla libreria legale (§4.1) e l'OK
> dell'utente. La produzione resta sospesa (`production_hold.py`) e in manutenzione con le sue esenzioni.

## Release criterion
- **9B**: llama-server della build `host.env` `LLAMA_COMMIT` 15fcfc7, l'unica dell'host (9B e OCR), compilata
  con `cuda-nvml-dev-13-4`. Qwen3.5-9B Q4_K_M con `--lora` daylex-v1, percorso e sha256 in `llm.env`.
  4 slot × 65536 token, KV q4_0, `--cache-ram 8192`, ubatch 512. `LEAN_HARNESS=on` in `api.env`.
- **OCR** (rfc/074 B): MiniCPM-OCR e layout PP-DocLayoutV4 sulla GPU condivisa, `paddlepaddle-gpu` 3.3.1 cu130
  per URL e hash più 18 pin CUDA nel lock dell'OCR. L'unità apre solo i device NVIDIA; CPU 200%, **4 GB**
  (picco misurato 2,65 GB), 128 task.
- **Libreria legale**: una generazione della pipeline (rfc/034-035) con `release_id` e il suo indice dense, entro
  i 30 giorni che install.sh verifica (§4.1).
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

## Proposal
### 1. Nel repository — fatto (09-12)
- c5a2f50: env, unità, lock dell'OCR, `deploy/snapshot.sh save|restore NOME` (copia esatta dell'installato,
  solo root; mai la sospensione né i dati).
- Difetti trovati dalla finestra, ciascuno con il suo test e `check.py --host trainer` verde:
  - 74732f8: `nvml.h` per 15fcfc7; `LEAN_HARNESS` mancava (sarebbe partito il server completo, non il misurato);
  - 10dcd0e: un bias ricostruito da solo fermava ogni rilascio a «legal sources» (difetto dall'inizio);
  - cc2cd32: il release check non leggeva il pin per URL; il venv dell'API (21-11) si teneva pip;
  - 19285fe: worker OCR a 4 GB.

### 2. Sull'host — fatto (09-12; sospensione tolta solo per la prova, manutenzione senza esenzioni)
1. Unità una tantum copiate in `/srv/daylex/retired/units-20261209` e rimosse; riavvio su 7.0.0-48.
2. `snapshot.sh save novembre` (5d72f152bf6e): 1,7 GB.
3. `rebuild.ps1 -HostName trainer -FreshLegal`, poi senza: installazione completa, smoke 503 (manutenzione).
4. Verifiche:
   - VRAM 12,99 GB a riposo, 13,43 GB al massimo con due fascicoli scansionati e durante run_evals;
   - worker OCR: 0 riavvii, picco 2,65 GB (88% dei 3 GB di prima) e 21 task;
   - `release_check`: sorgente, venv e sospensione ok. Restano la voce spenta dal flag
     `/etc/daylex/disable-gemma-voice` (24-11) e grammar e retrieval spente come l'08-12;
   - run_evals sull'API isolata, libreria di novembre (quella del candidato), ricerca dense/rrf: **24 e 22**
     contro 24 a 4 × 32768. Falliscono sempre `crea_diffida` e `relazione_anonimizza`, come nel candidato; gli
     altri cambiano tra le corse. Nessuna perdita misurabile dal 64k;
   - fascicolo_e2e, 2 conversazioni: 24/42. L'atto fallisce sempre: senza l'app nessun editor conferma la bozza.
5. `save dicembre` (7,5 GB) → `restore novembre` (health 5d72f152bf6e, 1 × 32768, `release_check` lo rivede)
   → `restore dicembre` (health identica, OCR ok).
6. Sospensione, `daylex off`, manutenzione rimessa identica (per hash), grammar e retrieval spente, GPU libera.
- Effetti collaterali:
  - il riavvio ha svuotato `/tmp/daylex-neg-yCSum2` e `/tmp/daylex-qseries-code`, non nostre;
  - il file della sospensione è stato ricreato con un'ora nuova;
  - l'autoremove ha tolto `libnss3-tools`;
  - la voce è stata riscaricata (3,1 GB);
  - `daylex-tuning` ora è abilitato.

### 3. Rilascio (OK dell'utente, dopo §4.1)
- Libreria legale della pipeline installata e indice dense allineato (`RETRIEVAL_INDEX`).
- Sospensione tolta: il file e i drop-in `90-daylex-production-hold.conf`, poi
  `systemctl enable daylex-api daylex-llm` e `systemctl enable --now daylex-grammar daylex-retrieval`.
- `daylex on`, app `daylex-client` con `embedded_browser`, manutenzione chiusa con le esenzioni intatte.
- Ritorno: `snapshot.sh restore novembre`. Riporta anche `/etc/daylex` com'era, chiavi di accesso comprese.

### 4. Prerequisiti fuori dal codice (decisione dell'utente)
1. **Libreria legale.** Quella di novembre ha 34 giorni e install.sh ne accetta 30. `-FreshLegal` costruisce con
   `legal.build` una libreria più povera:
   - 111 atti contro 127, 18.867 articoli contro 21.388;
   - mancano GDPR, AI Act, NIS2, TUIR, TUB, TUF, D.Lgs. 81/2008, 286/1998, D.P.R. 380/2001 e altri 7;
   - 11 lacune, nessuna versione temporale;
   - nessun `release_id`, quindi la ricerca dense ricade sempre sulla lessicale.
   È installata adesso, dietro la sospensione. Strade possibili:
   - (a) nuova generazione con la pipeline di rfc/035 e il suo indice (raccomandata);
   - (b) novembre con un'eccezione esplicita ai 30 giorni;
   - (c) quella di bootstrap (sconsigliata).
2. Il pianificatore cloud usa il login Claude Code del titolare per tutti gli account (rfc/059).
3. Dossier Architettura e informativa promettono «nessun dato verso servizi di IA esterni».
4. Schema dei metadati per Opus (rfc/050 addendum 02-12).
5. Voce Gemma: resta spenta dal flag dell'host o si accende al rilascio.

## Alternatives
- **Server completo**: la LoRA lì fa 248 contro 244, ma tiene in vita le regole che leggono la richiesta.
- **OCR sulla CPU (rfc/074 A)**: il 9B non rallenta, ma l'attività finisce dopo.
- **Ritorno ricostruendo novembre da sorgente**: 5d72f152bf6e non è un commit; la copia è l'unico ritorno esatto.
- **1 × 262144**: oltre 64k il 9B non legge in modo affidabile.

## Decision
Proposta. §1 e §2 fatti e misurati; §3 aspetta §4.1 e l'OK al rilascio.

## Consequences
- Un solo ramo, `master`, e una sola RFC di rilascio aperta.
- Il ritorno è una copia esatta dell'installato di novembre, provata il 09-12 in entrambe le direzioni.
- Dopo il rilascio, ciascuna con il suo RFC e una misura con `run_evals`:
  1. un solo produttore della libreria legale: bootstrap e `-FreshLegal` devono passare dalla pipeline, o il
     limite dei 30 giorni impone a ogni rebuild una libreria più povera;
  2. ragionamento sulla risposta finale delle letture, con un tetto di 16k;
  3. controllo di attribuzione: un valore citato sta nel documento a cui la risposta lo attribuisce;
  4. LoRA riaddestrata fino a 64k, o spenta per richiesta nelle letture lunghe; fonderla nel GGUF vale −20% di
     decode ma cambia l'eval;
  5. budget del documento aperto (24000 caratteri); precedenza al 9B sulla GPU (leva C di rfc/074);
  6. copia della LoRA fuori dall'host: oggi esiste solo in `/srv/daylex/models/vertical`;
  7. ritiro delle regole di rfc/063 §3; pulizia dei nomi superati (`rename-host.sh`, `paper_agent`,
     `SuccessExitStatus=143` della grammatica); `fascicolo_e2e` con un editor che conferma; prova a 20 utenti.
