# RFC 068 — page_ocr segnala le regioni che il server ha tagliato, e lo slot contiene il budget degli autori

> Status: **ACCEPTED (§1) · REJECTED (§2) · REJECTED (§3)** · Classification: **LTS REQUIRED**
> Punto 1 di rfc/067 (livelli L4 e L6). §1 costruito l'08-12 su richiesta dell'utente; §2 e §3 misurati lo stesso
> giorno, il §3 anche sulle tabelle reali di hard1 e su CPU. Resoconto: `src/reports/docs/ocr-livelli-2026-12-08`.

## Release criterion
- **Contratto pubblico.**
  - `page_ocr.Page` ha il campo `cut`: le regioni la cui risposta il server ha fermato prima della fine (0.4.0, in
    coda, default 0).
  - `Settings` torna all'ordine dei campi di 0.2.0, con `layout_provider` in coda.
- **Comportamento osservabile.** Una pagina con una regione tagliata esce dal worker `read` con la ragione
  `cut_regions`, e il fascicolo la tiene `uncertain`, come una pagina con una regione non risposta (`unread_regions`).
- **Runtime:** invariato (`OCR_MODEL_CTX_SIZE` = 16384, 2 slot da 8192), perché il §2 è respinto.

## Context
- **La perdita era silenziosa.**
  - Il log del server diceva `truncated = 1` e la risposta aveva `finish_reason: "length"`, ma la pagina usciva `read`.
  - L'SDK 1.0.5 normalizza `finish_reason` (`backends/dialects.py`), poi `_execute_block` (`pipeline/_blocks.py`)
    tiene solo testo e token: il blocco resta `ok` e `failed_blocks` resta 0.
- **Il budget degli autori non entra nello slot.**
  - `prompts.py` dà a una tabella 8192 token di risposta (al testo 4096, ai titoli 512).
  - Il prompt di un ritaglio a pagina intera (9 fette d'immagine) ne vale 2414-2700, e lo slot è 8192 in tutto.
  - Il comando llama.cpp del README degli autori ha lo stesso slot; la quick start dell'SDK serve `max_model_len`
    40960.
- **Misura** (08-12, `probe_e.py`, `probe_f.py`, `queue_e.sh`, `queue_f.sh` in `$F/probe`).
  - Pagine sintetiche fatte di una sola tabella (data, protocollo, importi; carattere mono), lette dal worker di
    produzione (`ocr_worker.minicpm`), con MiniCPM-OCR su GPU.
  - Le tabelle del 07-12 (`probe_d`) andavano su due pagine PDF e se ne leggeva una sola: i loro denominatori erano
    sbagliati, il taglio no.

  | Tabella su una pagina | slot 8192 (0.4.0) | slot 12288 | 3 strisce, slot 8192 |
  |---|---|---|---|
  | 64 × 8, corpo 4 pt | 512/512, `read` | 512/512, `read` | 512/512, `read` |
  | 60 × 10, 4 pt | 513/600, `uncertain` | 594/600, `read` | 600/600, `read` |
  | 70 × 8, 3,2 pt | 495/560, `uncertain` | 503/560, `read` | 560/560, `read` |
  | 70 × 10, 3,2 pt | 107/700, `uncertain` | 132/700, `read` | 698/700, `read` |
  | 74 × 10, 2,8 pt | 105/740, `uncertain` | 142/740, `read` | 739/740, `read` |

  - Le cifre sono chiavi esatte. Con 3 strisce le righe intere sono 64, 60, 70, 68, 73.
  - Con 4 strisce le chiavi esatte sono 512, 600, 560, 699, 740.
  - Con 2 strisce la 70 × 8 dà 350/560 (35 righe intere) e si dice `read`: due bande non bastano.
  - Tempi su GPU per pagina: 14-17 s intera, 20-21 s con 2 strisce, 25-27 s con 3, 31-34 s con 4.
- **Il limite è la risoluzione, non lo slot.**
  - Con lo slot da 12288 le tabelle a 3,2 e 2,8 pt finiscono la risposta e sono comunque sbagliate (0 righe intere).
  - L'SDK riduce un ritaglio a pagina intera in 9 fette, e un corpo di 3 pt arriva al modello di pochi pixel.
  - Una striscia è un ritaglio più piccolo, che le stesse 9 fette vedono più grande.
- **Su CPU, come in produzione** (8 thread, 2 slot da 8192), la lettura intera esce come su GPU:
  - la 64 × 8 esce `read` con 512/512 in 80,6 s;
  - le altre quattro escono `uncertain`, in 84-100 s; nessuna è `failed`;
  - la 70 × 8 legge 131/560 invece di 495: su calcoli diversi la decodifica greedy diverge, il segnale resta.
  - La prima misura (`failed` a 188 s) aveva il server a un thread su 8, perché la coda esportava
    `OMP_THREAD_LIMIT=1` per il client del layout e il llama-server lo ereditava.
- **Le strisce sulle tabelle reali** (`probe_g.py`, 84 pagine-tabella di hard1, GPU; 3 strisce della pagina):

  | | intera | 3 strisce |
  |---|---|---|
  | Chiavi esatte | 3331/3381 | 3270/3381 |
  | Chiavi mancanti su pagine dette `read` | 2 | 45 |
  | Righe intere | 887/945 | 810/945 |
  | Tempo per pagina | 7,5 s | 21,3 s |

  - Le pagine migliori sono 9 e le peggiori 23: una banda che taglia una riga, o che resta senza intestazione, perde
    dati senza segnale.
  - Sulle tabelle dense corte (12-20 righe, da 3,2 a 2,4 pt) la lettura intera dà 1021/1024 e il taglio non scatta.
  - Su CPU le 3 strisce della 64 × 8 e della 60 × 10 leggono tutto, ma in 137 e 145 s. Sulle pagine reali sbiadite
    danno le stesse chiavi (±1) nel triplo dei 24-40 s della lettura intera.
- **L5 non copriva le tabelle illeggibili.** Lette intere con lo slot grande, gli importi escono «513,532,59», due
  virgole in nessuna lingua: oggi `GROUPED_FIGURE` le segna (doc_extract 0.8.0, rfc/071).

## Proposal
### 1. Il segnale (fatto: page_ocr 0.4.0 e il worker)
- **Il conteggio in page_ocr.**
  - `PageReader.read` passa all'SDK, per quella pagina, l'engine condiviso avvolto (`_Counted`).
  - `recognize` e `predict_crop` chiamano l'engine vero e contano le risposte con `finish_reason == "length"`; il
    resto passa com'è.
  - Ogni pagina ha un wrapper, e un lock protegge le regioni in volo. Senza TTS è una chiamata per regione, quindi
    `Page.cut` conta regioni.
- **Il worker.**
  - `cut` > 0 dà `CUT_REGIONS`, e `OcrResult.outcome()` rende `uncertain` le ragioni di `WORDS_MISSING`.
  - Le regioni non risposte prevalgono nella ragione. Una pagina senza testo con regioni perse o tagliate è `failed`.
  - Il worker passa `Settings` per nome. page_ocr 0.3.0 aveva messo `layout_provider` sesto e il worker non partiva
    più: lo ha trovato il probe dell'08-12, perché i test del server usavano un `Settings` finto per posizione.

### 2. Lo slot da 12288 (respinto)
Completa le tabelle leggibili, ma su quelle troppo fitte toglie l'unico segnale: tre pagine illeggibili passano da
`uncertain` a `read`. Si riapre solo con un segnale di illeggibilità che non dipenda dal taglio.

### 3. La rilettura a strisce di una regione tagliata (respinta)
**La proposta.**
- Opt-in in `Settings`: una regione con `finish_reason` "length" si rilegge nel suo ritaglio diviso in 3 bande.
- Le bande si tagliano sulla riga di pixel con meno inchiostro entro il 3% di ciascun terzo.
- Le tabelle delle bande si uniscono e sostituiscono la regione.

**Perché è respinta.**
- **Perde righe senza segnale.** Sulle tabelle reali le bande tagliano righe e intestazioni (23 pagine peggiori, 45
  chiavi mancanti su pagine dette `read`). Sostituire una regione `cut` con le sue bande renderebbe `read` una pagina
  forse incompleta: lo stesso difetto del §2.
  - Le bande misurate sono della pagina, non del ritaglio della regione. Il meccanismo della perdita (bordo dentro una
    riga, intestazione solo nella prima banda) è lo stesso; la frequenza sulle regioni non è misurata.
- **Nessun verificatore.** rfc/067 §2 vuole che una rilettura valga solo se un controllo deterministico lo decide
  (righe continue tra le bande, totali che quadrano), e per una tabella qualsiasi oggi non c'è.
- **Su CPU non sta nel budget.** `PAGE_TIMEOUT_S` = 180 s vale per tutta la pagina nel worker, e lettura intera più 3
  strisce fanno circa 85 + 140 = 225 s.

**Si riapre** con bande sovrapposte, le righe doppie fuse e un verificatore di continuità, misurate su tabelle reali
tagliate, e con un budget di pagina che le contenga su CPU.

## Alternatives
- **Dedurre il taglio dai token:** dipende dalla configurazione del server. `finish_reason` è il server che lo dice.
- **Patch dell'SDK** perché il blocco diventi `failed`: un fork da mantenere, e il testo utile andrebbe perso.
- **Slot più grande o un solo slot da 16384:** misurato al §2, toglie il segnale senza leggere meglio.
- **Rendere la pagina a più di 300 dpi:** l'SDK riduce comunque il ritaglio alle stesse fette; la striscia no.
- **Due strisce invece di tre:** più rapide (20-21 s), ma la 70 × 8 perde 210 chiavi dicendo `read`.
- **Contare il taglio come `unread`:** confonde "nessuna risposta" con "risposta incompleta", che si curano in modo
  diverso.

## Decision
- **§1** accettato e costruito (page_ocr 0.4.0).
- **§2** respinto sui numeri.
- **§3** respinto sui numeri:
  - sulle quattro tabelle sintetiche tagliate le 3 strisce leggono 2597 chiavi su 2600 contro 1220;
  - sulle 84 tabelle reali perdono 61 chiavi esatte e 45 in silenzio;
  - su CPU non stanno nei 180 s della pagina.
- Il raggruppamento a virgole è in doc_extract 0.8.0 (rfc/071).

## Consequences
- Una tabella troppo lunga o fitta smette di passare per letta: chi legge la vede incerta e va all'originale, su GPU
  come su CPU (80-100 s a pagina).
- **Test che la smentirebbero.**
  - Una pagina la cui regione torna con `finish_reason: "length"` esce `read` senza ragione
    (`test_regions_the_server_stopped_short_are_counted_page_by_page`,
    `test_a_page_with_a_region_the_model_server_cut_short_is_uncertain_never_read_whole`).
  - `probe_e.py` con slot 8192 dà una tabella tagliata `read`.
- Il rilascio del server con page_ocr resta in rfc/064.
