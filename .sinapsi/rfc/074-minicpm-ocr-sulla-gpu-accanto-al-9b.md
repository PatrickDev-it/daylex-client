# RFC 074 — MiniCPM-OCR sulla GPU accanto al 9B

> Status: **ACCEPTED, B** (08-12)
> - Origine: l'utente, «Metterei l'OCR sulla GPU accanto al 9B… massima accuracy e fluidità del page_ocr».
> - Misure: il report `src/reports/docs/gpu-ocr-9b-2026-12-08`.
> - Classificazione: **LTS REQUIRED**.
> - Il rilascio sta in rfc/064.

## Release criterion
È un cambio di runtime: non cambia il contratto di `page_ocr` né il protocollo con l'app.
- `ocr.env` mette sulla GPU MiniCPM-OCR, cioè modello, mmproj e bozza DSpark:
  - `OCR_MODEL_GPU_LAYERS=99`;
  - `OCR_MODEL_FLASH_ATTN=on`;
  - la scheda del 9B in `CUDA_VISIBLE_DEVICES`;
  - `OCR_MODEL_PARALLEL=2` × 8192.
- Il layout (PP-DocLayoutV4 + deform, rfc/070) va sulla GPU:
  - `OCR_LAYOUT_DEVICE=gpu`;
  - nel lock dell'OCR, `paddlepaddle-gpu` 3.3.1 cu130 al posto di `paddlepaddle`, più 18 librerie CUDA da PyPI, ogni
    pin con l'hash del file Linux x86_64 cp313;
  - nell'unità `daylex-ocr`, i soli device NVIDIA al posto di `PrivateDevices=yes`, e
    `SupplementaryGroups=video render`.
- Una sola build di llama.cpp, la 15fcfc7, per il 9B e per l'OCR: le misure sono fatte con quella.
- Il ritorno indietro sta tutto in `ocr.env`:
  - `OCR_LAYOUT_DEVICE=cpu` usa la stessa venv;
  - il blocco CPU del modello sono le righe di oggi.

## Measurements (08-12, trainer, unità `daylex-perf-*` con i limiti di produzione, pagine sintetiche)
1. **Memoria.** Il picco con 9B (4 × 32768, LoRA) + OCR (2 slot) + layout su GPU è **11,74 GB su 16,31**, con un
   margine di 4,5 GB.
2. **Fluidità**, OCR da solo su hard1 (147 file):
   - layout su GPU: **53 file/min**, con i limiti CPU di oggi;
   - layout su CPU: 19,1 file/min con 8 CPU e `PADDLE_PDX_CPU_NUM_THREADS=4`, 6,2 file/min con i limiti di oggi;
   - con il layout su CPU, il 91% del tempo del worker è inferenza di Paddle, e più slot OCR non servono.
3. **Contesa.** Il primo cancello (p95 del primo token peggiorato al massimo del 15%) non passa in nessuna
   configurazione con l'OCR sulla GPU:
   - con 4 utenti: +24% con il layout su CPU, +50-65% con il layout su GPU, con 1 o 2 slot;
   - con 1 utente: +53%, e il decode scende da 58 a 35 token/s.
   - La causa è che due processi attivi si dividono la scheda a turni.
   - Per un fascicolo, il costo totale per il 9B è uguale nei due casi: 557 s a −19% con il layout su CPU, 333 s a
     −34% su GPU. Il layout su GPU lo concentra in meno tempo.
4. **Fedeltà.** Invariata:
   - hard1: McNemar p ≥ 0,69 in ogni prova;
   - set4 su GPU in contesa: 0 e 0 chiavi diverse su 4060.

Leve del 9B misurate per rfc/064:
- `--cache-ram 8192` porta le conversazioni di 3 turni, 8 utenti su 4 slot, da 41 a 72 token/s;
- ubatch 1024 peggiora;
- la LoRA a runtime costa il 20% del decode.

## Decision
**B, GPU condivisa.** È la configurazione del Release criterion; l'utente l'ha scelta l'08-12.

Il cancello cambia unità di misura. Contano:
- il tempo con cui la richiesta della persona è conclusa, fascicolo compreso;
- a parità di accuratezza e qualità.

Non conta la latenza del 9B presa da sola. Le parole dell'utente: «preferisco un rallentamento del 9B ma una velocità
complessiva del compimento del task… meglio più lento ma più accurato in questo settore».

Che cosa ne segue:
- La B conclude un fascicolo di 147 pagine in 5,5 minuti, contro i 9,3 del layout su CPU. Il 9B rallenta solo in
  quei minuti.
- La fedeltà resta la stessa.

Alternative:
- **A. OCR su CPU.** Respinta: 80-100 s a pagina sulle tabelle.
- **C. Precedenza al 9B.** Resta un possibile passo successivo, con un suo RFC, solo se la misura sul tempo di
  compimento lo giustifica:
  - il worker manderebbe una nuova regione solo mentre il 9B non sta generando, letto dalle sue metriche;
  - in page_ocr servirebbe un punto di attesa prima di ogni regione.

## Consequences
- La GPU diventa condivisa. Il margine di 4,5 GB e il parallel fisso fanno sì che un picco dell'OCR non faccia fallire
  un'allocazione del 9B; un errore CUDA dell'OCR riavvia solo `daylex-ocr-model` o `daylex-ocr`.
- Il worker, che legge pagine non fidate, ottiene l'accesso ai device della GPU. Gli restano rete solo localhost,
  nessuna capability e file system in sola lettura.
- La venv dell'OCR passa da 1,2 a 5,6 GB.
- Paddle stampa una traccia `FatalError` innocua a ogni SIGTERM.
- Il rilascio segue rfc/064 e l'OK esplicito dell'utente.
- La VRAM che resta, circa 4,5 GB, è quella che il contesto del 9B può usare oltre i 4 × 32768 (rfc/064 §1).
