# OCR a livelli: misure e decisioni, 07-08/12/2026

Le misure che stanno dietro rfc/067, cioè l'ordine dei livelli di lettura di una pagina scansionata, e le quattro RFC
costruite o decise da queste misure:
- rfc/068: tagli, slot e strisce;
- rfc/069: le note;
- rfc/070: il layout V4 con la correzione della deformazione;
- rfc/071: i controlli deterministici.

Tutte le pagine sono sintetiche. Passano dal percorso di produzione: `ocr_worker.minicpm`, poi page_ocr, poi
MiniCPM-OCR 1.0 su llama-server, poi `fascicolo` e `doc_extract`. I token chiave si contano con `evals.fidelity`, e
due letture si confrontano con il test esatto di McNemar sulle chiavi. Il resoconto dei motori del giorno prima è
`../ocr-motori-2026-12-07`.

## Esito

| Livello | Cosa fa | Esito |
|---|---|---|
| L0 strato di testo | il testo incorporato, se usabile | regge: 276.056 chiavi al 100% nel file da 10.000 pagine |
| L1 geometria | pagina dritta | invariato |
| L2 layout | regioni e ordine di lettura | **PP-DocLayoutV4 con correzione della deformazione** (page_ocr 0.5.0, rfc/070) |
| L3 riconoscimento | MiniCPM-OCR, slot di 8192 token | slot da 12288 respinto; TTS con Jev respinto |
| L4 completezza | regioni non risposte o tagliate | **una regione tagliata rende la pagina incerta** (page_ocr 0.4.0, rfc/068 §1) |
| L5 verifica | forme che nessun documento scrive | **IBAN, codice fiscale, date, cifre a virgole** (doc_extract 0.8.0, rfc/071) |
| L6 rilettura mirata | le regioni segnate, rilette in strisce | **non adottata** (rfc/068 §3) |
| L7 la persona | pagina incerta, note giuste | **le note contano tutta la lettura** (doc_extract 0.7.0, rfc/069) |

Ogni livello lascia un segnale e mai una correzione indovinata. L'unica eccezione è l'IBAN, che si rimette a posto
solo quando la sua cifra di controllo lo conferma.

## Banchi

- **set4** (il quotidiano): 14 documenti in 10 varianti, 4060 chiavi.
- **hard1** (il duro): 147 pagine e 4263 chiavi, con fax, storte, timbri, foto di sbieco, pieghe e sbiadite.
  È descritto nel resoconto dei motori.
- **extreme1**: 6090 chiavi in dieci varianti:
  - matrice ad aghi;
  - inchiostro trapassato;
  - carta carbone;
  - retino di stampa;
  - JPEG a qualità 10;
  - poca luce;
  - carta colorata;
  - capovolta;
  - filigrana;
  - appunti a penna.
- **dm1**: la matrice ad aghi preparata da sola (`make_dm.py`).
- **Tabelle dense** su una sola pagina, con data, protocollo e importi in carattere mono:
  - lunghe: da 64 × 8 a 4 pt fino a 74 × 10 a 2,8 pt (`probe_e.py`, `probe_f.py`);
  - corte: 12 o 20 righe da 3,2 a 2,4 pt (`probe_g.py short`).
- **Le 84 pagine-tabella reali di hard1** (`probe_g.py real`).
- **long**: un fascicolo da 10.000 pagine (`evals.fidelity long`) con:
  - testo incorporato;
  - pagine ibride;
  - scansioni in tutte le varianti;
  - pagine bianche;
  - pagine enormi, minuscole e ruotate.

## Risultati

### L2: il layout (rfc/070, `risultati/v3-v4deform-*.txt`)

| Banco | V3 (SDK 1.0.5), esatte | V4 + deform (SDK 1.0.6), esatte | Solo V3 / solo V4 | p |
|---|---|---|---|---|
| set4 | 99,88% | 99,98% | 1 / 5 | 0,22 |
| hard1 | 97,91% | 98,03% | 40 / 45 | 0,66 |
| extreme1 | 94,20% | 94,79% | 31 / 67 | 0,00035 |

- **Errori silenziosi** con i controlli 0.8.0, `risultati/l5-*.txt`:
  - di valore, sui tre banchi: V3 63, V4 + deform 59;
  - di forma su hard1: 16 contro 28, cioè punteggiatura e abbreviazioni nei riferimenti, con il numero intatto. È la
    deroga al cancello di rfc/067 §6, scritta in rfc/070.
  - La revisione chiave per chiave è in `revisione-v4-hard1.txt`.
- **Layout su CPU**, 20 pagine: V3 2,74 s a pagina con un thread, V4 1,94; con 4 o 8 thread V3 2,8 e V4 1,8
  (`layout_bench.sh`, `risultati/layout-cpu.txt`).
- **L'SDK 1.0.6** legge V3 come l'1.0.5: hard1 97,94% contro 97,91%.

### L3: il riconoscimento

- **Jev**, il giudice OCR degli autori (TTS dell'SDK, la migliore di 4 letture):
  - separa le regioni sbagliate con un'AUROC di 0,82 su hard1 e 0,91 su extreme1;
  - le regioni sbagliate però scendono appena, da 175 a 173 e da 197 a 189;
  - le chiavi cambiano poco: 6 contro 4 (p = 0,75) e 21 contro 12 (p = 0,16);
  - costa 4,7 volte il calcolo. Respinto (`jev_*`, `queue_jev*.sh`, `risultati/jev-*.txt`).
- **Slot da 12288 token** (rfc/068 §2):
  - completa le tabelle leggibili;
  - quelle troppo fitte finiscono la risposta comunque sbagliate (≤ 142/740 chiavi) e passano da `uncertain` a
    `read`.
  - Respinto: toglie l'unico segnale (`risultati/taglio-gpu-12288.txt`).

### L4: il taglio (rfc/068 §1, `probe_e.py`, `risultati/taglio-gpu-8192.txt`, `strisce-sintetiche.txt`)

| Tabella su una pagina (GPU) | slot 8192, page_ocr 0.4.0 | slot 12288 | 3 strisce, slot 8192 |
|---|---|---|---|
| 64 × 8, 4 pt | 512/512, `read` | 512/512, `read` | 512/512 |
| 60 × 10, 4 pt | 513/600, `uncertain` | 594/600, `read` | 600/600 |
| 70 × 8, 3,2 pt | 495/560, `uncertain` | 503/560, `read` | 560/560 |
| 70 × 10, 3,2 pt | 107/700, `uncertain` | 132/700, `read` | 698/700 |
| 74 × 10, 2,8 pt | 105/740, `uncertain` | 142/740, `read` | 739/740 |

Prima di 0.4.0 tutte queste pagine uscivano `read`. Una tabella di 70 righe ne dava 29 intere.

**Su CPU**, con il server come `daylex-ocr-model` (8 thread, 2 slot da 8192), le cinque pagine escono come su GPU
(`risultati/intera-cpu-8thread.txt`):
- la 64 × 8 esce `read` con 512/512 in 80,6 s;
- le altre quattro escono `uncertain`, in 84-100 s contro 14-15 della GPU;
- nessuna supera i 180 s.

Le letture tagliate però non sono uguali a quelle della GPU. La 70 × 8 legge 131 chiavi su 560 invece di 495: con
calcoli diversi la decodifica greedy diverge. È il segnale del taglio, non la lettura, a proteggere entrambe.

### L5: i controlli deterministici (rfc/071, `l5_marks.py`, `l5_score.py`)

Chiavi alterate su pagine non segnalate, valutate sulle letture salvate senza rileggerle:

| Banco · lettura | doc_extract 0.7.0 | 0.8.0 |
|---|---|---|
| hard1 · V3 | 43 | 32 |
| hard1 · V4 + deform | 50 | 47 |
| extreme1 · V4 + deform | 80 | 59 |
| set4 · V3 / V4 + deform | 1 / 1 | 1 / 0 |
| dm1 · matrice ad aghi | 246 | 186 |

- Nessun falso allarme su alcun banco.
- **Restano invisibili:**
  - i codici senza controllo letti con un sosia (`730236O54`);
  - le cifre cambiate in una forma valida (`5,18%` → `5,13%`).

### L6: la rilettura in strisce (rfc/068 §3, `probe_f.py`, `probe_g.py`)

- **Sulle quattro tabelle tagliate** (GPU):
  - 3 strisce leggono 2597 chiavi su 2600, dove la lettura intera ne leggeva 1220;
  - 2 strisce ne perdono 210 senza dirlo.
- **Sulle 84 pagine-tabella reali di hard1** (GPU), le 3 strisce peggiorano:

  | | Lettura intera | 3 strisce |
  |---|---|---|
  | Chiavi esatte | 3331/3381 | 3270 |
  | Chiavi mancanti | 2 | 45, su pagine dette `read` |
  | Righe intere | 887/945 | 810 |
  | Tempo per pagina | 7,5 s | 21,3 s |

  Le pagine migliorano in 9 casi e peggiorano in 23. Una striscia che taglia l'intestazione o una riga perde dati in
  silenzio (`risultati/strisce-sintesi.txt`, ricavato da `strisce-*.jsonl` con `strisce_sintesi.py`).
- **Sulle tabelle dense corte** la lettura intera basta: 100% fino a 2,8 pt e 237/240 a 2,4 pt. Il taglio non le
  segnala, e non ce n'è bisogno.
- **Su CPU**, con il server come `daylex-ocr-model` (`risultati/strisce-cpu.jsonl`):
  - le 3 strisce della 64 × 8 e della 60 × 10 leggono 512/512 e 600/600, ma in 137 e 145 s, a 44-53 s a striscia;
  - sulle quattro pagine reali sbiadite la lettura intera prende 24-40 s;
  - lì le strisce danno le stesse chiavi (±1) nel triplo del tempo.
- **Il budget.** Nel worker `PAGE_TIMEOUT_S` = 180 s vale per tutta la pagina. Una regione tagliata, riletta in 3
  strisce dopo la lettura intera, ne chiederebbe circa 85 + 140 = 225.
- **Decisione: non adottata** (rfc/068 §3):
  - le strisce perdono righe senza segnale sulle tabelle reali;
  - nessun verificatore deterministico (righe continue, totali) decide quando la rilettura vale (rfc/067 §2);
  - su CPU non sta nel budget della pagina.

  Una tabella tagliata resta `uncertain`, e chi legge va all'originale.

### L7 e il file da 10.000 pagine (rfc/069, `evals.fidelity long`, `risultati/fascicolo-10000-pagine.txt`)

- **Testo incorporato:** 276.056 chiavi al 100%.
- **Pagine strane** (enormi, minuscole, ruotate, ibride): dal 99,67 al 100%.
- **Scansioni:** 95,60%, contro il 95,50% delle stesse pagine lette da sole.
- **Pagine bianche:** nessuna delle 34 riceve testo.
- **Tempo:** 59 minuti su GPU per le 495 pagine OCR, con al massimo 6,3 GB di memoria.
- **Note:** la scheda diceva ancora «120 pagine lette con OCR», cioè i conti della prima fase. Da doc_extract 0.7.0
  le note sono quelle della copertura: 495 pagine.

## Un errore di misura, corretto

- **La causa.** Le code delle prove esportano `OMP_THREAD_LIMIT=1`, che è l'impostazione di produzione del client del
  layout. Il llama-server di prova è compilato con OpenMP e la ereditava: su CPU lavorava con 1 thread su 8.
- **Cosa ha invalidato.** Due prove su CPU, `queue_e.sh` (cpu8192) e la prima fase CPU di `queue_g.sh`. Da lì veniva
  l'affermazione di rfc/067 e rfc/068 che su CPU una tabella densa supera i 180 s ed esce `failed`.
- **La correzione.**
  - `with_minicpm.sh` ora avvia il server con `env -u OMP_THREAD_LIMIT`, e il client mantiene il limite.
  - Le prove su CPU sono state rifatte: `queue_gcpu.sh`, `queue_ecpu.sh`.
  - L'unità di produzione `daylex-ocr-model` non ha quel limite, quindi la produzione non ne era toccata.
- Le uscite a un thread sono in `risultati/errore-un-thread.txt`; sul trainer restano `g-cpu-1thread*` e
  `e/cpu8192.out`.

## Come rifarlo

- **Script** (`script/`), lanciati dalla cartella del server con `PYTHONPATH=.:../modules/doc_extract:../modules/page_ocr`:
  - `with_minicpm.sh`: serve MiniCPM-OCR come `daylex-ocr-model` e lancia un comando contro di lui;
  - `sdk_bench.py`: una configurazione dell'SDK, cambiata per chiave, sul percorso di produzione;
  - `queue_*.sh`: le code, nell'ordine in cui sono girate;
  - `probe_*.py`, `review_v4.py`, `l5_*.py`, `strisce_sintesi.py`: le prove e le loro valutazioni.
- **Ambienti** (`ambienti/`):
  - `sdk106env.freeze.txt`: l'ambiente di V4, cioè il lock OCR di produzione con `minicpm-ocr` 1.0.6, PaddleOCR 3.8.0
    e PaddleX 3.8.0. `deploy/ocr-requirements.lock` lo riproduce pin per pin;
  - `sdk106.constraints.txt`: i vincoli usati per costruirlo;
  - `jev-venv.freeze.txt`: l'ambiente di Jev.
- **Impronte SHA-256:**
  - PP-DocLayoutV4, l'archivio che l'SDK 1.0.6 scarica: `77ecec9d38126535936f73892fffd9dcc1c0a90ed86d8d1288c24c9017670618`;
  - V4 `inference.pdiparams`: `7d05848c1c8639b11c550b3579c46050079489d1dceb236e84c373ba29cbcc8b`;
  - V4 `inference.json`: `9c4cdcecfee996d8c3f209b896ed10171e5e82821e8de5fdeecdef8769a3793b`;
  - V3 `inference.pdiparams`: `70bd316b0582769ec968829fd1feb1a6a58b7c941b938327e551b6b12b45c137`;
  - MiniCPM-OCR-Jev (revisione `6bd2b4b932bb`), `MiniCPM-OCR-Jev-F16.gguf`:
    `34c8b3216e614a92193898c68bac0cdcf28cf31b44ae470006fc2ae28033b4eb`;
  - MiniCPM-OCR-Jev, `mmproj-model-f16.gguf`: `cad9364b900f79a90c12e371aa07a7cb901966c9f673262379c31b051eeb313a`;
  - MiniCPM-OCR 1.0: le impronte in `src/server/deploy/ocr.env`.
- **Sul trainer:** `/srv/daylex/experiments/vert-20261127/fidelity/`, con:
  - i banchi `set4/`, `hard1/`, `extreme1/`, `dm1/` e `long/`;
  - le prove in `probe/` e le uscite dei controlli in `probe/l5/`;
  - gli ambienti in `engines/`.
