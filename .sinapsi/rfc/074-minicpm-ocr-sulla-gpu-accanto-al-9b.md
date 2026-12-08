# RFC 074 — MiniCPM-OCR sulla GPU accanto al 9B

> Status: **PROPOSED** (08-12, l'utente: «Metterei l'OCR sulla GPU accanto al 9B… massima accuracy e fluidità del
> page_ocr») · Classification: **LTS REQUIRED**

## Release criterion
Runtime, nessun cambio di contratto di `page_ocr` né di protocollo con l'app.
- `ocr.env` mette MiniCPM-OCR (modello, mmproj e bozza DSpark) sulla GPU: `OCR_MODEL_GPU_LAYERS` pieno,
  `OCR_MODEL_FLASH_ATTN=on`, `CUDA_VISIBLE_DEVICES` sulla scheda del 9B, `OCR_MODEL_PARALLEL` scelto dalla misura.
- Il layout (PP-DocLayoutV4 + deform, rfc/070) resta su CPU: 1,9 s a pagina, e Paddle GPU sarebbe un altro lock.
- Il ritorno alla CPU è un blocco solo di `ocr.env` (le righe di oggi).

## Context
- Oggi l'OCR gira su CPU a 8 thread (`OCR_MODEL_GPU_LAYERS=0`, `CUDA_VISIBLE_DEVICES=`): le tabelle dense chiedono
  80-100 s a pagina, contro ~11 s a file su GPU (rfc/070, hard1 11,3 s/file).
- La GPU del trainer ha 16 GB. Il 9B daylex-v1 (Q4_K_M + LoRA, KV q4_0) è il servizio principale e non deve perdere
  né contesto né latenza percepibile.
- La fedeltà è la stessa su CPU e GPU (stesso GGUF Q8, stesso layout): la GPU cambia la fluidità, non le chiavi.
  Va comunque riverificata su set4 (99,98%, 1 silenzioso), perché le somme in virgola mobile differiscono.
- Il build dell'OCR c'è: `vert-20261127/llama-new/src/build` è il commit 15fcfc7, con CUDA e `draft-dspark`.
  `/opt/daylex/ocr/bin` invece non esiste ancora: lo crea l'installazione al rilascio (rfc/064).

## Proposal
Misurare, poi decidere. Le misure si fanno con i servizi di produzione fermi (hold attivo), con
`systemd-run --uid=trainer --nice=19`, a GPU libera dai job chatstory dell'utente.
1. **Memoria.** Picco di VRAM del 9B a `LLM_PARALLEL` × `LLM_CTX_SIZE` di rilascio con LoRA, poi dell'OCR a
   `OCR_MODEL_PARALLEL` 1, 2 e 4 con `OCR_MODEL_CTX_SIZE` 16384; margine richiesto ≥ 1 GB.
2. **Fluidità OCR.** Pagine al minuto su hard1 (147 pagine) a parallel 1, 2, 4, da solo e con il 9B che risponde.
3. **Contesa.** Latenza del primo token e token/s del 9B su un prompt fisso mentre l'OCR legge un fascicolo; il
   cancello è ≤ 15% di peggioramento sul p95.
4. **Fedeltà.** set4 e hard1 su GPU: chiavi esatte ed errori silenziosi entro il rumore della lettura su CPU.
5. **Scelta.** Il parallel più alto che passa 1-4. Se nessuno passa con il 9B, l'OCR resta su CPU e si misura
   una via di mezzo (solo mmproj e bozza su GPU).

## Alternatives
- **Restare su CPU.** Fedeltà identica, ma 80-100 s a pagina sulle tabelle: un fascicolo di 50 pagine diventa
  un'ora.
- **Spegnere il 9B durante la lettura.** Toglie l'assistente proprio mentre il fascicolo entra.
- **Una seconda GPU.** Non c'è sul trainer.

## Decision
In attesa delle misure 1-4. L'08-12 alle 15:00 (ora italiana) la GPU era occupata dai job chatstory dell'utente
(cinque `reconstruction.exe`, 14,4 GB su 16).

## Consequences
- La GPU diventa condivisa: un picco dell'OCR non deve mai far fallire un'allocazione del 9B. Il margine del punto 1
  e il parallel fisso lo garantiscono; un errore CUDA dell'OCR riavvia solo `daylex-ocr-model`.
- Il rilascio segue rfc/064 e l'OK esplicito dell'utente.
