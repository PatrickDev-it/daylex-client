# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (07-12 notte, dopo la pulizia del disco)
- Un solo ramo: `master`. HEAD = commit della pulizia, sopra 6726ec3 (memoria), c59bc9d (doc_extract 0.5.0) e
  4a6fc59 (banco di fedeltà, doc_extract 0.4.0, page_ocr 0.2.0). Nessun push: l'unico remote è `daylex-client`.
  - I file di memoria .sinapsi si committano a parte.
- `python check.py --host trainer`: exit 0 (moduli 202, server 1781 passati e 1 saltato, ruff, tripwire 0).
- **Produzione = server di novembre** (source 5d72f152bf6e). Non ha doc_extract, agent_providers, page_ocr né il
  servizio MiniCPM (/opt/daylex/ocr assente, daylex-ocr-model inactive).
  - Rilasciare i moduli vuol dire rilasciare il server di master, cioè rfc/064. **Decide l'utente**: rfc/064
    completo, oppure il server di master col 9B base, misurato prima.
- Una sola RFC viva: **rfc/064**. La regola di rfc/063 resta: nessuna regola del server che legga la richiesta senza
  un RFC.
- Daylex in manutenzione con 2 esenzioni; finché dura, le prove possono fermare daylex-llm. daylex-llm e daylex-api
  sono attivi.

## Disco del trainer (pulizia 07-12)
- 231 GB liberi su 457 (era 76; la soglia di ~69 resta).
- Manifest: `src/reports/docs/pulizia-disco-2026-12-07/` (fonti e revisioni, sha256.txt, freeze dei due ambienti).
- Sono stati tolti e si riscaricano:
  - i GGUF candidati (Inkling Q8 e IQ3, Gemma 26B, Gemma 12B), il Qwen 27B IQ3, gemma-4-E2B (voce: URL e sha in
    deploy/voice.env), gemma-3-270m, Spark;
  - train/hf (Qwen3.5-9B rev c2022362…, Spark, gemma-12B nf4), tts/models Qwen3-TTS, le ISO delle VM;
  - gli ambienti train/venv e vert-20261127/trainenv, le cache.
- **Per riaddestrare** (recipe/lora.sh usa `$V/trainenv` e la base HF): ricreare trainenv da trainenv.freeze.txt
  (Python 3.14, torch 2.11.0+cu128), riscaricare Qwen/Qwen3.5-9B alla revisione registrata e verificare le impronte.
- Restano: models/vertical, tts/runs, scratch e datasets, i dischi delle VM, experiments (risultati e backup),
  llama-new, ocr/prodenv, i pesi OCR, il 9B di produzione, /home/daylex/.cache/{huggingface,Daylex}.
- deploy/q8_lab.py e q8_artifacts.py nominano percorsi tolti (attrezzi del vaglio Q8 di novembre).

## Fedeltà dei documenti (src/server/evals/fidelity.py)
- Host: F=/srv/daylex/experiments/vert-20261127/fidelity.
  - Lettura: `[SRC=dir] $F/fidelity_read.sh SET_DIR`, ~70 min per 140 file, unità daylex-* a nice 19.
  - Cartelle: set/, set4/, src5/, reports/, logprobs/.
- set4 con doc_extract 0.5.0: 99-100% per variante, righe 90/90, 0 mancanti, 0 fantasmi.
  - Un solo alterato silenzioso, "DLgs.", che norms_in legge comunque come D.Lgs.
- LEGAL_REFERENCE (doc_extract identifiers.py): un falso positivo nuovo si corregge aggiungendo la forma a `_OTHER_*`.
- I logprob dell'OCR non segnalano gli errori: il modello sbaglia con p 0,99-1,0.

## Prossimi passi
1. L'utente decide il rilascio (vedi sopra).
2. Passo 4: banco OCR più difficile (fax veri, pagine storte, timbri, prospettiva), poi MiniCPM contro TeleOCR (vLLM o
   transformers su GPU) e PaddleOCR-VL 1.6 (GGUF). Ora lo spazio c'è.
3. Correzioni della revisione critica: A2 (c.p.c senza punto → c.p.), A1, M1, A5 per pagina, A3, A6, licenza e
   py.typed; poi le strutturali.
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

## Non toccare (aggiornato 07-12 con la pulizia)
- models/vertical (sola lettura), tts/runs, tts/scratch, tts/datasets, tts/data, i dischi delle VM, srcprod, src32,
  il 9B di produzione, i pesi OCR, experiments/*/ (risultati e backup), /home/daylex/.cache/{Daylex,huggingface}.

## Vincoli
- Mai leggere /etc/daylex/*.env: le porte stanno in src/server/deploy/common.env (API 8787).
- Solo dati sintetici. GPU solo con unità daylex-*. Mai modificare uno script in esecuzione (.new + mv).
- Nessuna notifica push non richiesta. Mai scrivere su /mnt/daylex-model-audit.
- Scrivere solo nel workspace; file temporanei nello scratchpad.
- Test con `python check.py --host trainer` o in una cartella /tmp propria sull'host.
- Un cambio di modulo alza la versione e ha una nota nel README.
- Il bash di questo PC collassa `\\` anche negli heredoc quotati: le regex si scrivono con Edit o Write.
