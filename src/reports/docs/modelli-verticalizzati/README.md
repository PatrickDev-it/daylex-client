# Modelli verticalizzati di Daylex

Il catalogo di ogni modello che Daylex ha adattato ai propri compiti, con i dati da cui ha imparato e la ricetta che
l'ha prodotto. I file stanno sul trainer in `/srv/daylex/models/vertical/`, fuori dagli esperimenti: una pulizia degli
esperimenti non li tocca. Questo file è la fonte del catalogo; sull'host ne sta una copia come `README.md`.

- **Integrità.** Ogni file è in sola lettura (0444, root) e il suo hash è in `SHA256SUMS`. Per verificarli:
  `cd /srv/daylex/models/vertical && sudo sha256sum -c --quiet SHA256SUMS`.
- **Uso.** Un adattatore si serve sopra il suo modello base con `llama-server ... --lora <cartella>/adapter.gguf`.

## I modelli

| Cartella | Base | Dati | Stato |
|---|---|---|---|
| `qwen3.5-9b-daylex-v1` | Qwen3.5-9B Q4_K_M (produzione) | `sft-qwen27b-lean-20261128` | **candidato al rilascio** |
| `qwen3.5-9b-daylex-u32` | Qwen3.5-9B Q4_K_M | `sft-inkling-qwen27b-src32-20261203` | misurato, peggiore della v1 |
| `gemma-4-12b-daylex-v1` | Gemma 4 12B it Q4_K_M (addestrata su nf4) | `sft-qwen27b-lean-20261128` | misurato, peggiore del 9B |
| `qwen3.8-27b-daylex-mixed` | Qwen3.8-27B (quantizzazione propria) | calibrazione su testo Daylex | respinto (rfc/031) |

Ogni cartella di adattatore contiene:
- `adapter.gguf`, l'adattatore da servire;
- `adapter/`, i pesi PEFT finali e i checkpoint `step-N`;
- `train.log`, il registro dell'addestramento;
- `adapter.gguf.log`, il registro della conversione.

### qwen3.5-9b-daylex-v1 (lora-9b, 01-12)
- **Dati.** 1693 esempi di addestramento e 48 di validazione. Vengono dalle run pulite del Qwen 27B insegnante sui 512
  casi di addestramento, sul server snello, in due passate (queue16 e queue16b, 28-11).
- **Addestramento.** QLoRA, 2 epoche, max-len 20480, template `qwen3.5-9b.jinja`, `--offload --cpu-embeddings`. In
  tutto 424 passi in 42603 s; la loss di validazione scende da 0,606 a 0,197.
- **Misure.** Server src32 snello, KV q4_0, 4 × 32768.

  | Insieme | v1 | Produzione |
  |---|---|---|
  | Casi di test (256, mai visti) | 251 | 60 |
  | Casi di sviluppo (256) | 244 | 52 |
  | run_evals (2 corse da 30) | 24 e 24 | 12 e 12 |

  - Con il server completo: 248 sullo sviluppo.
  - Con Spark come revisore: 247 sullo sviluppo.
- **Riferimenti.** Il confronto completo è in [../modelli-2026-12-02/README.md](../modelli-2026-12-02/README.md).

### qwen3.5-9b-daylex-u32 (lora-u32, 04-12)
- **Dati.** 3729 esempi di addestramento e 48 di validazione. Vengono dalle run pulite di Inkling (KV f16) e del Qwen
  27B (KV q8_0) sui 512 casi di addestramento, su src32 (mine.py: 4172 esempi su 490 casi).
- **Addestramento.** 1 epoca, gli altri parametri come la v1. In tutto 467 passi in 49213 s; la loss di validazione
  scende da 0,846 a 0,308. `train.log.1796366784` è l'addestramento interrotto il 04-12 da needrestart.
- **Misure.**
  - Test: 240.
  - Sviluppo: 234.
  - run_evals: 24 e 22.
  - Contro la v1 è peggiore: +7 −20, p=0,02.
- **Da separare.** Sono cambiati insieme i dati e le epoche: la causa del peggioramento resta da isolare.

### gemma-4-12b-daylex-v1 (lora-gemma, 30-11)
- **Dati.** Gli stessi della v1 del 9B.
- **Addestramento.** Sulla base HF `gemma-4-12B-it-nf4`, 424 passi in 157537 s; la loss di validazione scende da
  1,077 a 0,227.
- **Misure.** Sviluppo: 231, con Spark come revisore, contro 247 del 9B v1 nella stessa coppia (p=0,007).

### qwen3.8-27b-daylex-mixed (04-11)
- **Cos'è.** Il Qwen 27B quantizzato a misto Q3_K_M (output Q6_K, embedding Q5_K, ssm Q8_0/Q5_K), con una matrice di
  importanza calibrata su 73728 token di testo Daylex. Non è un fine-tuning.
- **File accanto.** `imatrix.gguf`, i manifesti e i testi di calibrazione, i registri della quantizzazione.
- **Misure.** 304 su 384 contro 336 del 27B originale: respinto (rfc/031, ADR 015).

## Dati (`datasets/`)
- `sft-qwen27b-lean-20261128.jsonl`, con `.mine.out`: 1876 esempi su 433 casi puliti di 979 passati.
- `sft-inkling-qwen27b-src32-20261203.jsonl`: 4172 esempi su 490 casi.
- Ogni riga è una richiesta completa al modello con la sua risposta. I dati sono sintetici: vengono dallo split train
  di `src/server/evals/q8_hard.py` (512 casi, 8 famiglie), disgiunto dai casi di sviluppo e di test. Nessun dato di
  clienti.

## Ricetta (`recipe/`)
- **Script.**
  - `lora.sh`: `trainx`, poi `to_gguf` con `convert_lora_to_gguf.py` di llama.cpp.
  - `trainx.py`: QLoRA nel suo ambiente di addestramento.
  - `mine.py`: le run pulite dei casi passati diventano esempi.
- **Template.** In `templates/` i template di chat usati per addestrare.
- **Versione di llama.cpp.** In `llama.cpp.txt`.
- **Basi HF per riaddestrare e convertire.** Tolte dal disco il 07-12; si riscaricano, con le impronte, come dice
  `../pulizia-disco-2026-12-07/README.md`. Stavano in `/srv/daylex/train/hf`: `Qwen3.5-9B`, `gemma-4-12B-it-nf4`,
  `Spark-X2.5-4B`.
