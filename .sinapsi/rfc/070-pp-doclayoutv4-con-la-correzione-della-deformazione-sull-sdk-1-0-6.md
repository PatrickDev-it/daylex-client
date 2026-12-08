# RFC 070 — PP-DocLayoutV4 con la correzione della deformazione, sull'SDK 1.0.6

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**
> Punto 3 di rfc/067 (livello L2, il layout). Deciso l'08-12 dopo la revisione uno per uno degli errori silenziosi e
> la riprova su set4. Costruito lo stesso giorno (page_ocr 0.5.0, commit 1083e6b, check sul trainer verde). Il
> rilascio in produzione segue rfc/064. Resoconto: `src/reports/docs/ocr-livelli-2026-12-08`.

## Release criterion
- **Dipendenze.**
  - `deploy/ocr-requirements.lock` passa a `minicpm-ocr` 1.0.6, PaddleOCR 3.8.0 e PaddleX 3.8.0; gli altri 73 pin e i
    loro hash non cambiano.
  - È l'ambiente misurato (`sdk106env`, 76 pin uguali). Installato da zero con `--require-hashes`, `pip check` passa.
  - I pesi V4 li scarica `install.sh` con `ensure_layout_model` dell'SDK 1.0.6, che verifica lo SHA-256
    `77ecec9d…7670618`.
  - Licenza Apache-2.0 (scheda ufficiale `PaddlePaddle/PP-DocLayoutV4`).
- **Contratto pubblico:** `page_ocr` 0.5.0, con `Settings.layout_deform` in coda e default False.
  - `Settings` rifiuta la correzione con un lettore che non la fa (`DEFORMING`), perché V3 la ignorerebbe in silenzio.
  - L'extra `engine` è 1.0.6.
- **Runtime:** `ocr.env` nomina cartella, lettore e correzione, e il worker li passa per nome:
  - `OCR_LAYOUT_DIR=…/PP-DocLayoutV4_infer`;
  - `OCR_LAYOUT_PROVIDER=ppdoclayout4_paddlex`;
  - `OCR_LAYOUT_DEFORM=1`.
- **Il test del lock:** `test_the_ocr_lock_installs_the_engine_page_ocr_names` tiene il lock allineato al pin `engine`
  di page_ocr.

## Context
Misure del 07-12 e dell'08-12, MiniCPM-OCR su GPU, sul percorso di produzione (`sdk_bench.py`, `evals.fidelity`).
Si è cambiata una variabile alla volta, e una seconda lettura di 1.0.5/V3 dà il rumore.

| Banco | Configurazione | Chiavi esatte | Alterate in silenzio | Mancanti | s/file |
|---|---|---|---|---|---|
| hard1 (147 pagine, 4263 chiavi) | 1.0.5 V3 | 97,91% | 43 | 10 | 13,6 |
| | 1.0.6 V3 | 97,94% | 45 | 10 | 13,5 |
| | 1.0.6 V4 | 97,98% | 54 | 14 | 11,3 |
| | 1.0.6 V4 + deform | 98,03% | 50 | 14 | 11,3 |
| extreme1 (6090 chiavi) | 1.0.5 V3 | 94,20% | 61 | 96 | 13,2 |
| | 1.0.6 V4 + deform | 94,79% | 83 | 81 | 11,1 |
| set4 (4060 chiavi, 08-12) | 1.0.5 V3 | 99,88% | 1 | 0 | — |
| | 1.0.6 V4 + deform | 99,98% | 1 | 0 | — |

- **McNemar esatto sulle chiavi, V3 contro V4 + deform.**

  | Banco | Solo V3 / solo V4 + deform | p |
  |---|---|---|
  | set4 | 1 / 5 | 0,22 |
  | hard1 | 40 / 45 | 0,66 |
  | extreme1 | 31 / 67 | 0,00035 |

  Mai peggio, e meglio in modo significativo sulle pagine peggiori.
- **Layout su CPU**, 20 pagine di hard1:
  - con un thread, come in produzione: V3 2,74 s a pagina, V4 1,94;
  - con 4 o 8 thread: V3 2,8 s, V4 1,8.
  - La correzione usa la deformazione che V4 predice con le regioni: una trasformazione geometrica al ritaglio, non
    un secondo modello.
- **Dove V4 guadagna:**
  - matrice ad aghi (da 48,44 a 52,05%), inchiostro trapassato, poca luce, filigrana, JPEG 10;
  - righe dei timbri (hard1, da 87 a 93%);
  - la correzione porta le righe capovolte da 95 a 99%.
- **Dove V4 perde:** il fax.
- **V3 sull'SDK 1.0.6 legge come su 1.0.5** (hard1 97,94 contro 97,91%): chi resta su V3 con l'extra `engine` non
  perde.

## Revisione degli errori silenziosi (08-12)
- **Come.** È fatta con i controlli di doc_extract 0.8.0 (rfc/071), nati da questa revisione. Ciascuna lettura è
  valutata con il proprio testo verificato (`l5_marks.py`, `l5_score.py`).
- **Due classi di errore.**
  - Di valore: cambia ciò su cui una persona agisce (un carattere di un codice, una cifra, la sezione o la lettera di
    un riferimento).
  - Di forma: cambiano solo segni, spazi o lettere di un'abbreviazione.

| Banco | Silenziosi V3 → V4 + deform | di valore | di forma |
|---|---|---|---|
| set4 | 1 → 0 | 0 → 0 | 1 → 0 |
| hard1 | 32 → 47 | 16 → 19 | 16 → 28 |
| extreme1 | 59 → 59 | 47 → 40 | 12 → 19 |

- **Il rumore** tra due letture di V3 è 2 (hard1 34 contro 32; di valore 18 contro 16).
- **Gli errori di valore, chiave per chiave.**
  - hard1: 10 solo V4, 7 solo V3, 9 in comune. Tre dei 10 sono `730236O54`, che anche V3 legge `730236054`: V3 usciva
    segnato per un altro identificativo sulla pagina.
  - extreme1: 24 solo V4, 31 solo V3.
  - Sui tre banchi gli errori di valore sono 63 con V3 e 59 con V4 + deform.
  - I controlli non danno falsi allarmi su alcun banco.
- **Il test di smentita** della proposta era: «cifre o date cambiate da V4 che V3 leggeva giuste e che nessun
  controllo segnala».
  - Alla lettera è soddisfatto: `5,18%` diventa `5,13%`, `618720L12` diventa `618720112`.
  - Ma era a senso unico. Lo stesso test rovesciato smentisce V3: `28/782897/E` diventa `…/F`, `F40I36144746204`,
    `Sez. III` diventa `Sez. II`.
- **Il cancello di rfc/067 §6** non passa alla lettera su hard1, per gli errori di forma: +12 oltre il rumore
  (`comma1.lett`, `(UF)`).

## Decision
**Adottato: V4 con la correzione, sull'SDK 1.0.6.**
- Le chiavi esatte non peggiorano mai (extreme1 +36, p = 0,00035).
- Gli errori di valore non aumentano: 63 → 59 sui tre banchi, e hard1 +3 sta dentro il rumore.
- Il layout è più rapido del 30% su CPU.

**Il prezzo** sono gli errori di forma nei riferimenti normativi (hard1 +12), dove il numero resta giusto. È la
deroga a rfc/067 §6, scritta qui e da rivedere con l'utente prima del rilascio (rfc/064).

## Alternatives
- **V4 senza deform:** stessa esattezza, ma 4 errori silenziosi in più su hard1 e le righe capovolte non corrette.
- **Restare su 1.0.5/V3:** si perdono il guadagno significativo sulle pagine peggiori, il 17% del tempo per file su
  GPU e il 30% del layout su CPU, e restano più errori di valore.
- **Scegliere il layout per pagina** (V3 per i fax): bisognerebbe riconoscere il fax prima del layout, e nessuna
  misura dice che pagherebbe.

## Consequences
- **Il ritorno a V3** è un blocco solo: le tre righe di `ocr.env` (cartella V3, nessun lettore, nessuna correzione) e
  le tre del lock. Con il lock a 1.0.5, `ensure_layout_model` scarica V3.
- **Test che smentirebbero la scelta:**
  - una riprova su altre pagine dove V4 + deform lascia più errori di valore di V3, oltre il rumore;
  - oppure set4 che peggiora.
- **Gli errori di forma nei riferimenti restano invisibili a L5.** `LEGAL_REFERENCE` riconosce un riferimento a un
  carattere da uno noto, non la punteggiatura. Un controllo di forma è un'altra RFC, se servirà.

## Deroga approvata (08-12)
L'utente ha accettato la configurazione «9B daylex-v1 sul server snello, pianificatore cloud e MiniCPM-OCR con
layout V4», e con essa la deroga a rfc/067 §6 sugli errori di forma nei riferimenti. Il rilascio segue comunque
rfc/064 e il suo OK esplicito.
