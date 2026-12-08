# MiniCPM-OCR sulla GPU accanto al 9B: misure, 08/12/2026

Le misure di rfc/074 e la configurazione che ne segue per la produzione del 9B daylex-v1 con MiniCPM-OCR.

**Condizioni**
- Host: trainer (Ryzen 9 5900X, 121 GB, RTX 5060 Ti 16311 MiB), produzione sospesa, GPU libera.
- Unità: ogni servizio gira in un'unità transitoria `daylex-perf-*` (uid trainer, nice 19), con i limiti della sua
  unità di produzione salvo dove la tabella dice altro.
- Cartella: ogni prova lavora in `/tmp/daylex-perf-074`, rimossa alla fine.
- Pagine: tutte sintetiche, hard1 (147 file, 4263 chiavi) e set4 (140 file, 4060 chiavi).
- Lettura e punteggio:
  - le pagine passano dal worker di produzione (`daylex_server.ocr_worker` sul suo socket);
  - le chiavi si contano con `evals.fidelity` e si confrontano con la lettura di riferimento `read-106v4d` (V4 +
    deformazione, rfc/070) con il test esatto di McNemar.
- Carico sul 9B: `script/load.py`, con prompt da 12.000 token di documenti sintetici e risposte di 300 token a
  lunghezza fissa (`ignore_eos`).

**Configurazione del 9B misurata**
- Qwen3.5-9B Q4_K_M con LoRA daylex-v1;
- 4 slot da 32768, KV q4_0, `--no-kv-unified`, flash attention, batch 2048 e ubatch 512;
- llama.cpp 15fcfc7.

## Esito

| Domanda di rfc/074 | Risposta |
|---|---|
| 1. Memoria | 9B + OCR (2 slot) + layout su GPU: picco **11,74 GB di 16,31**, margine 4,5 GB (richiesto ≥ 1 GB) |
| 2. Fluidità OCR | da solo: **53 file/min** con il layout su GPU, 19,1 con il layout su CPU, 6,2 con i limiti di oggi |
| 3. Contesa | **il cancello di +15% sul p95 non passa con nessuna configurazione** in cui l'OCR usa la GPU mentre il 9B risponde |
| 4. Fedeltà | invariata: hard1 McNemar p ≥ 0,69 in ogni prova; set4 su GPU 0 e 0 chiavi diverse su 4060 |

La contesa non dipende da quanti slot ha l'OCR, ma da quanto spesso usa la GPU:
- i due processi si dividono la scheda a turni;
- finché l'OCR lavora, il 9B rende circa due terzi;
- per lo stesso fascicolo, il costo totale per il 9B è uguale con il layout su CPU o su GPU (557 s a −19% contro
  333 s a −34%).

Il layout su GPU concentra quel costo in meno tempo.

## OCR da solo, hard1

Il modello OCR è sulla GPU in tutte le prove, con 2 slot da 8192 salvo dove indicato.

| Prova | Worker | Thread Paddle | File/min | s a file p50 / p95 | VRAM picco |
|---|---|---|---|---|---|
| ocr-p2-w2 | 200% di 4 CPU (oggi) | 10 | 6,19 | 38,5 / 48,9 | 3,73 GB |
| ocr-p2-w2-c8 | 800% di 8 CPU | 10 | 14,28 | 16,3 / 21,8 | 3,73 GB |
| ocr-p2-w2-c8-t6 | 800% di 8 CPU | 6 | 16,46 | 14,4 / 18,2 | 3,73 GB |
| **ocr-p2-w2-c8-t4** | 800% di 8 CPU | 4 | **19,10** | 12,3 / 15,1 | 3,73 GB |
| ocr-p3-w3-c8-t3 | 800% di 8 CPU, 3 slot | 3 | 19,47 | 17,8 / 23,2 | 4,12 GB |
| ocr-p4-w4-c8-t2 | 800% di 8 CPU, 4 slot | 2 | 16,10 | 28,7 / 38,8 | 4,17 GB |
| ocr-p4-w4-c16 | 1600% di 16 CPU, 4 slot | 10 | 21,89 | 21,1 / 29,0 | 4,17 GB |
| **ocr-gl-p2-w2** | 200% di 4 CPU (oggi), layout su GPU | — | **53,07** | 4,2 / 5,5 | 4,55 GB |
| ocr-gl-p2-w2-c8-t4 | 800% di 8 CPU, layout su GPU | 4 | 55,72 | 4,1 / 5,5 | 4,55 GB |
| ocr-gl-p4-w4 | 200% di 4 CPU, layout su GPU, 4 slot | — | 53,13 | 8,4 / 11,2 | 5,36 GB |

**Perché il layout su CPU è il collo di bottiglia**
- Con il layout su CPU, il worker passa il 91% del tempo nell'inferenza di PP-DocLayoutV4 (`results/pyspy-t4.txt`).
- La GPU resta ferma: ogni pagina costa 20-30 secondi di CPU.
- `PADDLE_PDX_CPU_NUM_THREADS` decide i thread di ogni modello Paddle (10 se non è impostato). `OMP_NUM_THREADS` non
  ha effetto.

**Il layout su GPU**
- Porta il layout a circa 1 secondo a pagina.
- Rende inutili sia le CPU in più sia gli slot in più: con 4 slot si legge alla stessa velocità di 2, a latenza
  doppia.

## Il 9B da solo

| Prova | Utenti | Primo token p50 / p95 | Decode p50 | Token/s in totale | VRAM picco |
|---|---|---|---|---|---|
| llm-v1 | 4 | 5,89 / 7,97 s | 15,2 | 46,6 | 7,19 GB |
| llm-base (senza LoRA) | 4 | 5,03 / 6,64 s | 18,9 | 57,4 | 7,00 GB |
| llm-v1-ub1024 | 4 | 6,79 / 12,01 s | 14,8 | 43,6 | 7,30 GB |
| llm-v1-c1 | 1 | 4,62 / 4,79 s | 57,7 | 30,7 | 7,19 GB |

Conversazioni di 3 turni, con 8 utenti sui 4 slot (ogni turno aggiunge 1500 token):

| Prova | Primo token p50, turni 1 / 2 / 3 | Token/s in totale |
|---|---|---|
| llm-v1-turns-cram0 | 31,7 / 35,3 / 40,4 s | 41,2 |
| **llm-v1-turns-cram8g** (`--cache-ram 8192`) | 27,7 / 16,2 / 12,6 s | **72,4** |

**La cache dei prompt in RAM**
- Quando gli utenti sono più degli slot, una conversazione perde il suo slot tra un turno e l'altro.
- Con la cache in RAM, il turno successivo ritrova il prefisso (12.023 token in media) invece di ricalcolarlo.

**Prompt da 30.000 token**
- Con 4 utenti, il primo token arriva in 27-50 s.
- È il limite della prefill a 4 slot: non dipende da nessuna di queste leve.

## Contesa: il 9B mentre l'OCR legge

Il carico sul 9B parte 30 s prima delle pagine. Le misure contano le risposte finite fino a 30 s dopo l'ultima pagina.

| Prova | Utenti 9B | Layout | Slot OCR | File/min | Primo token p95 | Decode p50 |
|---|---|---|---|---|---|---|
| riferimento llm-v1 | 4 | — | — | — | 7,97 s | 15,2 |
| both-p2-w2-c8-t4 | 4 | CPU (8 CPU, 4 thread) | 2 | 15,83 | 9,91 s (+24%) | 12,3 (−19%) |
| both-gl-p2-w2 | 4 | GPU | 2 | 26,52 | 12,72 s (+60%) | 10,0 (−34%) |
| both-gl-p1-w2 | 4 | GPU | 1 | 24,39 | 12,69 s (+59%) | 10,2 (−33%) |
| both-gl-p1-w1 | 4 | GPU | 1, una pagina | 22,13 | 11,94 s (+50%) | 10,6 (−30%) |
| both-gl-p2-w2-set4 | 4 | GPU | 2 | 28,93 (set4) | 13,17 s (+65%) | 9,9 (−35%) |
| riferimento llm-v1-c1 | 1 | — | — | — | 4,79 s | 57,7 |
| both-gl-p2-w2-c1 | 1 | GPU | 2 | 27,26 | 7,33 s (+53%) | 35,3 (−39%) |
| both-gl-p1-w2-c1 | 1 | GPU | 1 | 25,90 | 7,27 s (+52%) | 34,5 (−40%) |

Nessuna risposta del 9B è fallita. La VRAM non ha mai superato 11,74 GB.

## Configurazione raccomandata

| Componente | Oggi | Raccomandata | Ritorno indietro |
|---|---|---|---|
| Modello OCR | CPU, 8 thread | GPU: `OCR_MODEL_GPU_LAYERS=99`, flash attention on, la scheda del 9B; 2 slot da 8192 | il blocco CPU di `ocr.env` |
| Layout OCR | CPU, 10 thread × 200% di 4 CPU | GPU: `OCR_LAYOUT_DEVICE=gpu`, `paddlepaddle-gpu` 3.3.1 cu130 nel lock dell'OCR | `OCR_LAYOUT_DEVICE=cpu`, stessa venv |
| Unità daylex-ocr | `PrivateDevices=yes`, 200% di 8,9,20,21, 3 GB | accesso ai soli device NVIDIA, `SupplementaryGroups=video render`; CPU e memoria invariate | — |
| Build llama.cpp | due: 7fe450e per il 9B, 15fcfc7 per l'OCR | una: 15fcfc7, quella con cui sono misurati il 9B e l'OCR | — |
| 9B | 1 slot, niente LoRA, `cache-ram 0` | `--lora` daylex-v1, 4 slot × 32768, `LLM_CACHE_RAM_MIB=8192`, ubatch 512 | `llm.env` di novembre |

Se il layout resta su CPU:
- il worker deve avere le 8 CPU che il modello OCR lascia libere (8-11 e 20-23, quota 800%);
- serve `PADDLE_PDX_CPU_NUM_THREADS=4`;
- si leggono 19 file al minuto, contro i 6 dei limiti di oggi.

**Il layout su GPU**
- Il lock dell'OCR guadagna 19 pin: paddlepaddle-gpu e le librerie CUDA da PyPI, tutti con l'hash del file Linux
  x86_64 cp313.
- paddlepaddle-gpu non è su PyPI. Si installa dall'URL del suo CDN con l'hash calcolato l'08-12
  (`dc920c514987a235ed1a54c6d2d3d82a9b8d8f056253a9fb80cc8fd2a176ac45`, 1,98 GB).
- La venv passa da 1,2 a 5,6 GB.
- Il worker, che legge pagine non fidate, ottiene l'accesso ai device della GPU. Restano tutte le sue altre chiusure:
  rete solo localhost, nessuna capability, file system in sola lettura.

## La decisione aperta: la precedenza sulla GPU

Il cancello di rfc/074 (+15% sul p95) presuppone che l'OCR possa stare sulla GPU senza farsi sentire. Le misure
dicono che non può: due processi attivi si dividono la scheda. Le strade possibili:

**A. L'OCR torna su CPU**
- Rispetta il cancello, perché il 9B è intatto.
- È 10 volte più lento: 80-100 s a pagina sulle tabelle (rfc/070).

**B. Condivisione**
- È la configurazione raccomandata qui sopra.
- Un fascicolo di 147 pagine entra in 5,5 minuti.
- Solo in quei minuti il 9B rende circa due terzi: per un utente da solo, 35 token/s invece di 58 e il primo token in
  7,3 s invece di 4,8.
- Fuori dall'ingresso di un fascicolo non cambia niente.

**C. Precedenza al 9B**
- Il worker non manda una nuova regione al modello OCR finché il 9B sta generando, e usa le pause del 9B.
- Il 9B resta intatto e l'OCR rallenta solo quando il 9B è occupato.
- È codice nuovo:
  - nel worker, il segnale si legge dalle metriche del 9B;
  - in page_ocr, un punto di attesa prima di ogni regione;
  - va proposto con un suo RFC e misurato con questi stessi script.

Raccomandazione: **B subito, C come passo successivo**. Il cancello di rfc/074 va riscritto in termini di fluidità
durante l'ingresso di un fascicolo, oppure mantenuto e soddisfatto con C.

## Altre leve misurate, fuori da questo rilascio

- **LoRA fusa nel GGUF**
  - La LoRA applicata a runtime costa il 20% in decode e il 17% sul primo token (llm-base contro llm-v1).
  - Un GGUF fuso eliminerebbe questo costo, ma cambia i numeri con cui daylex-v1 è stato valutato: servono un'eval
    e un RFC.
- **ubatch 1024**: peggiora tutto, resta 512.
- **Arresto di Paddle**: Paddle stampa una traccia `FatalError` quando riceve SIGTERM. È innocua, ma comparirà nel
  journal di daylex-ocr a ogni arresto.

## Riprodurre

Gli script stanno in `script/` e i risultati sintetici di ogni prova in `results/<prova>/`: `phase.log`, `load.json`,
`compare-*.txt` e `score-*.txt`.

```sh
P=/tmp/daylex-perf-074
git archive HEAD | ssh trainer "bash setup.sh $P"   # più l'export dei moduli, come check.py
ssh trainer "bash $P/script/phase.sh $P ocr ocr-gl-p2-w2 2 2"   # LDEV=gpu WVENV=<venv con paddlepaddle-gpu>
ssh trainer "bash $P/script/phase.sh $P both both-gl-p2-w2 2 2"
```

La venv con il layout su GPU (`ocrgpu`) si prepara a mano:
- come `ocrvenv`, ma dal lock dell'OCR senza la riga di `paddlepaddle`;
- poi `paddlepaddle-gpu==3.3.1`, dall'indice `https://www.paddlepaddle.org.cn/packages/stable/cu130/`;
- infine page_ocr con `--no-deps`.

Gli script sono descritti nella loro intestazione:
- `setup.sh`: prepara l'albero, le due venv e le pagine;
- `perf.sh`: le unità;
- `phase.sh`: una prova;
- `load.py`: il carico sul 9B;
- `queue_*.sh`: l'ordine in cui le prove sono girate l'08-12.

Le code c, d ed e sono fallite al primo comando, perché gli script avevano gli a capo CRLF. `queue_f.sh` le ripete.
