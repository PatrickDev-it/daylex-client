# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (07-12 notte, dopo il passo 4)
- **Rami e commit.** Un solo ramo: `master`.
  - HEAD = commit della memoria, sopra 6996901 (banco OCR duro e confronto dei motori), eb19407 (pulizia del disco),
    c59bc9d (doc_extract 0.5.0) e 4a6fc59 (banco di fedeltà).
  - Nessun push: l'unico remote è `daylex-client`. I file di memoria .sinapsi si committano a parte.
- **Check.** `python check.py --host trainer`: exit 0 (moduli 202, server 1782 passati e 8 saltati, ruff, tripwire 0).
  - 7 dei saltati sono i test delle varianti dure, che richiedono Pillow: l'ambiente di check non lo ha, il prodenv sì
    (17/17).
- **Produzione = server di novembre** (source 5d72f152bf6e). Non ha doc_extract, agent_providers, page_ocr né il
  servizio MiniCPM.
  - Rilasciare i moduli vuol dire rilasciare il server di master, cioè rfc/064.
  - **Decide l'utente**: rfc/064 completo, oppure il server di master col 9B base, misurato prima.
- **RFC.** Una sola RFC viva: **rfc/064**. La regola di rfc/063 resta: nessuna regola del server che legga la
  richiesta senza un RFC.
- **Manutenzione.** Daylex è in manutenzione con 2 esenzioni; finché dura, le prove possono fermare daylex-llm.
  - Sull'host girano solo daylex-llm (5,5 GB di GPU) e daylex-api; nessuna unità di prova attiva.

## Motori OCR (passo 4, chiuso)
- Resoconto: `src/reports/docs/ocr-motori-2026-12-07/README.md`.
  - Contiene le tabelle per variante, gli script (engine_read.sh, teleocr_page.py, crosscheck.py), i freeze degli
    ambienti e le impronte.
- **Decisione: MiniCPM-OCR resta.**
  - Banco duro (147 pagine, 4263 token): MiniCPM 97,98%, PaddleOCR-VL 1.6 94,70%, TeleOCR 92,40%, TeleOCR con
    segmentazione 94,96%. McNemar p < 1e-20 su tutti i confronti.
  - Banco quotidiano (set4): 99,88% contro 96,72% e 99,66%.
  - MiniCPM su GPU legge come su CPU (p=0,62).
- **Un secondo motore come controllo incrociato non conviene.** Prende meno della metà degli errori silenziosi e
  segna soprattutto pagine giuste.
- **Errori residui di MiniCPM**, che sono il bersaglio per doc_extract:
  - cifre scambiate negli importi del faxcopy (0 letto 8 o 9);
  - "gennaio" letto "gemaio";
  - "Sez. III" letto "Sez. II";
  - matricole con una O fra le cifre (ambigue per costruzione: non correggibili).
- **Sul trainer**, F=/srv/daylex/experiments/vert-20261127/fidelity:
  - hard1/: pagine, letture read*, report*.txt, compare.txt;
  - set4/: anche read-paddle-vl, read-teleocr e compare.txt;
  - src6/: copia del server usata;
  - engines/ (~15 GB, riscaricabili): paddleocr-vl-1.6, teleocr-weights, teleocr-src, vlenv, teleenv. Si possono
    togliere se serve spazio.
- **Comandi.**
  - Lettura MiniCPM: `[SRC=dir] [GPU=1] $F/fidelity_read.sh SET_DIR [--into CARTELLA]`.
  - Altri motori: `$F/engines/engine_read.sh paddle-vl|teleocr|teleocr-seg SET_DIR`, in un'unità daylex-* a nice 19.
  - TeleOCR vuole TELEOCR_GPU=0.6 con la scheda libera (cioè con daylex-llm fermo).

## Fedeltà dei documenti (src/server/evals/fidelity.py)
- Comandi:
  - `make [--hard] [--first SEED]`;
  - `read [--engine ...] [--into ...]`;
  - `score [--into ...]`;
  - `compare OUT CARTELLA...`.
- set4 con doc_extract 0.5.0: 99-100% per variante, 0 mancanti, un solo alterato silenzioso ("DLgs.").
- LEGAL_REFERENCE (doc_extract identifiers.py): un falso positivo nuovo si corregge aggiungendo la forma a `_OTHER_*`.
- I logprob dell'OCR non segnalano gli errori.

## Disco del trainer
- Circa 216 GB liberi su 457: erano 231 dopo la pulizia, gli engines ne hanno presi ~15. La soglia di ~69 resta.
- Manifest della pulizia: `src/reports/docs/pulizia-disco-2026-12-07/`.
- **Per riaddestrare:** ricreare trainenv da trainenv.freeze.txt (Python 3.14, torch 2.11.0+cu128), poi riscaricare
  Qwen/Qwen3.5-9B alla revisione registrata e verificare le impronte.
- deploy/q8_lab.py e q8_artifacts.py nominano percorsi tolti.

## Prossimi passi (nessuno avviato)
1. L'utente decide il rilascio (vedi sopra).
2. Idee per doc_extract dai residui OCR (alzano la versione e vanno nel README):
   - un nome di mese italiano a un carattere da quello noto rende la pagina incerta, come LEGAL_REFERENCE;
   - una verifica aritmetica di totali e saldi nelle tabelle, contro le cifre scambiate dei fax.
3. Correzioni della revisione critica: A2 (c.p.c senza punto → c.p.), A1, M1, A5 per pagina, A3, A6, licenza e
   py.typed; poi le correzioni strutturali.
4. Riavvio dell'host (kernel 7.0.0-44 in attesa).

## Revisione critica del 07-12 (aperta)
- A1 browser: bridge globale e messaggi non verificati.
- A2 citazioni senza punto finale.
- A3 timeout dei tool senza rilettura.
- A4 `lean` incompleto (rfc/063).
- A5 PDF senza isolamento per pagina.
- A6 errori dei provider e troncamenti trattati come successo.
- M1-M6: untrusted, FTS senza cifre, gold di retrieval, guard zip in docx, browser Windows, durabilità delle run.
- Trasversali: nessuna licenza, nessuna CI, nessun py.typed, extras con `==`, page_ocr fuori da ruff.

## Il confronto che decide (McNemar esatto)
| Configurazione | dev | test | run_evals dev + test |
|---|---|---|---|
| produzione, 9B base | 52 | 60 | 12 + 12 |
| 9B + v1, server snello | 244 | 251 | 24 + 24 |
| Inkling scrittore | 247 | 219 | 29 + 28 |
| Qwen 27B scrittore | 252 | 236 | 25 + 27 |
- Manca (rfc/064 §1): confronto per famiglia, scenari realistici, `relazione_sei_temi`, prova a 20 utenti.
- Per rifare Inkling o il 27B vanno riscaricati i GGUF (manifest).

## Non toccare
- models/vertical (sola lettura), tts/runs, tts/scratch, tts/datasets, tts/data, i dischi delle VM, srcprod, src32,
  il 9B di produzione, i pesi OCR, experiments/*/ (risultati e backup), /home/daylex/.cache/{Daylex,huggingface}.

## Vincoli
- **Dati, segreti e notifiche**
  - Mai leggere /etc/daylex/*.env: le porte stanno in src/server/deploy/common.env (API 8787).
  - Solo dati sintetici.
  - Nessuna notifica push non richiesta.
- **Host e GPU**
  - GPU solo con unità daylex-*.
  - Mai modificare uno script in esecuzione (.new + mv).
  - Mai scrivere su /mnt/daylex-model-audit.
  - Un servizio vLLM: aspettare che VLLM::EngineCore sparisca prima del motore seguente.
- **Workspace e test**
  - Scrivere solo nel workspace; file temporanei nello scratchpad, ma gli script che contano vanno anche sull'host.
  - Test con `python check.py --host trainer` o in una cartella /tmp propria sull'host.
- **Codice**
  - Un cambio di modulo alza la versione e ha una nota nel README.
  - Il bash di questo PC collassa `\\` anche negli heredoc quotati: le regex si scrivono con Edit o Write.
