# Motori OCR a confronto, 07-12-2026

Il motore di produzione (MiniCPM-OCR 1.0 con PP-DocLayoutV3, attraverso page_ocr) messo a confronto con i due
migliori motori aperti con licenza Apache secondo OmniDocBench: PaddleOCR-VL 1.6 e TeleOCR. Tutti leggono le stesse
pagine sintetiche e passano per lo stesso percorso (`fascicolo.extract`, con i controlli di doc_extract 0.5.0).
I token si contano tutti allo stesso modo (`evals.fidelity`).

**Esito: MiniCPM resta il motore migliore**, sulle pagine difficili e su quelle di tutti i giorni, quindi non si cambia
motore. Un secondo motore usato come controllo incrociato non conviene: cattura meno della metà degli errori silenziosi
e segnala molte pagine giuste.

## Banchi

- **Banco duro** (`make --hard --seeds 3 --first 10`, nuovo): 21 documenti mai usati per tarare alcuna regola, ognuno
  in 7 varianti, cioè 147 pagine e 4263 token chiave. Le varianti:
  - `fax204`: un fax vero, 204 × 98 dpi in bianco e nero, con l'intestazione, una striscia verticale e qualche riga persa;
  - `faxcopy`: la fotocopia di quel fax;
  - `skew`: una scansione storta di 3-7°, con il coperchio rimasto aperto su un lato;
  - `stamp`: un timbro tondo, una firma e un evidenziatore sopra il testo;
  - `keystone`: una foto di telefono fatta di sbieco, con un'ombra e la mano che si muove;
  - `curl`: una lettera piegata in tre e fotografata, ogni pannello con la sua inclinazione;
  - `faded`: una copia col toner che finisce.
- **Banco quotidiano** (`set4`, quello del 07-12): 14 documenti in 10 varianti, 4060 token.

## Motori

| Motore | Come gira | Versione |
|---|---|---|
| MiniCPM-OCR 1.0 (produzione) | llama-server su CPU, come `daylex-ocr-model`, e anche su GPU | `deploy/ocr.env` |
| PaddleOCR-VL 1.6 | la sua pipeline (paddleocr 3.7.0, layout su CPU), il modello 0.9B su llama-server su GPU | GGUF ufficiale `PaddlePaddle/PaddleOCR-VL-1.6-GGUF@511b0964` |
| TeleOCR | la sua pipeline (layout fatto dal modello, poi un blocco alla volta), vLLM 0.11 su GPU | pesi `XingChen-AGI/TeleOCR@a32e21d4`, codice `caipeng328/TeleOCR@1e71f4fe` |

TeleOCR è stato provato con entrambi i suoi modi di layout: `Detection` (quello predefinito) e `Segmentation` (che il
suo README consiglia per le pagine deformate).

## Risultati

Token esatti e, fra parentesi, token alterati senza che la pagina sia segnata incerta. Le tabelle complete, variante
per variante, sono in `confronto-banco-duro.txt` e `confronto-banco-quotidiano.txt`.

| | MiniCPM CPU | MiniCPM GPU | PaddleOCR-VL 1.6 | TeleOCR | TeleOCR seg. |
|---|---|---|---|---|---|
| Banco duro, esatti | **97,98%** | 97,94% | 94,70% | 92,40% | 94,96% |
| Banco duro, alterati (silenziosi) | 75 (42) | 77 (45) | 129 (69) | 185 (95) | 161 (91) |
| Banco duro, mancanti | 10 | 10 | 96 | 137 | 53 |
| Banco duro, righe di tabella intere | 94% | 94% | 89% | 78% | 85% |
| Banco quotidiano, esatti | **99,88%** | - | 96,72% | 99,66% | - |
| Banco quotidiano, alterati (silenziosi) | 5 (3) | - | 39 (39) | 12 (11) | - |
| Secondi per file, mediana (GPU) | - | 13,4 | 22,2 | 7,8 | ~8 |

Il test di McNemar è esatto e confronta i token esatti per uno e non per l'altro, sul banco duro.

| Confronto | Solo MiniCPM | Solo l'altro | p |
|---|---|---|---|
| MiniCPM contro PaddleOCR-VL | 165 | 25 | 1,7·10⁻²⁶ |
| MiniCPM contro TeleOCR | 274 | 36 | 1,7·10⁻⁴⁶ |
| MiniCPM contro TeleOCR con segmentazione | 165 | 36 | 6,2·10⁻²¹ |
| MiniCPM su GPU contro MiniCPM su CPU | 1 | 3 | 0,62 |

Sul banco quotidiano: 133 a 5 contro PaddleOCR-VL (p = 2,3·10⁻³³) e 13 a 4 contro TeleOCR (p = 0,049).

- **PaddleOCR-VL** scarta le note a piè di pagina e le intestazioni (nel layout `note` manca il 40% dei token). Su
  alcune pagine sbiadite non trova nessuna regione e restituisce una pagina vuota. Sulle pagine a bassa risoluzione
  sbaglia 28 token senza segnalarlo.
- **TeleOCR** nel modo `Detection` non raddrizza le pagine storte né le foto (skew 86%, keystone 89%). Con la
  segmentazione le recupera (99,7% e 97,9%), ma peggiora sul fax fotocopiato (77%).
- **MiniCPM** ha ancora questi punti deboli:
  - il fax fotocopiato (94,6%): cifre scambiate negli importi, 0 letto 8 o 9;
  - la copia sbiadita (97,0%);
  - il timbro (97,5%).
  I suoi errori silenziosi sono:
  - le matricole con una O fra le cifre, che il banco mette apposta e che nessun motore distingue;
  - "Sez. III" letto "Sez. II";
  - "gennaio" letto "gemaio";
  - la punteggiatura dei riferimenti.
  Gli IBAN letti male li segnala già il controllo di doc_extract.
- **GPU contro CPU:** MiniCPM legge allo stesso modo. La velocità misurata sulla CPU (60 s per file) non è indicativa,
  perché girava insieme alle altre prove.

## Un secondo motore come controllo

`crosscheck.py`: una pagina di MiniCPM che il resto non ha già segnato diventa incerta quando una cifra o un codice
che ha scritto non compare nel testo dell'altro motore.

| Banco | Controllo | Pagine segnate in più | Errori silenziosi presi | Pagine segnate tutte giuste |
|---|---|---|---|---|
| Duro (42 errori silenziosi su 26 pagine) | PaddleOCR-VL | 31 su 133 | 17 | 19 |
| Duro | TeleOCR | 52 | 18 | 38 |
| Duro | uno dei due | 60 | 20 | 45 |
| Quotidiano (3 errori silenziosi) | PaddleOCR-VL | 18 su 138 | 1 | 17 |
| Quotidiano | uno dei due | 20 | 1 | 19 |

Il controllo raddoppierebbe il tempo di lettura. In cambio cattura meno della metà degli errori silenziosi, e sulle
pagine di tutti i giorni quasi tutte quelle che segnala sono giuste. Per ora non conviene.

## Come rifarlo

- `src/server/evals/fidelity.py`:
  - `make --hard` costruisce il banco duro;
  - `read --engine minicpm|paddle-vl|http --into CARTELLA` legge con il motore scelto, ognuno nella sua cartella;
  - `compare` mette le cartelle una accanto all'altra.
- `engine_read.sh`: avvia il server del motore (llama-server, o `teleocr_page.py` per TeleOCR) e lancia read e score.
- Ambienti:
  - `vlenv.freeze.txt`: l'ambiente OCR di produzione più `paddlex[ocr,genai-client]==3.7.2`;
  - `teleenv.freeze.txt`: Python 3.12, torch 2.8.0+cu128, vLLM 0.11.0. Il `requirements.txt` di TeleOCR non si
    risolve (gradio contro pydantic), quindi l'ambiente si costruisce dal suo `pyproject`.
- Impronte:
  - PaddleOCR-VL: `paddleocr-vl-1.6.sha256.txt`;
  - TeleOCR, `model.safetensors`: `9817b18041bd96403f75e38a33b28ed0cd5fb2641f67eead673afabd3c408109`.
- Sul trainer: `/srv/daylex/experiments/vert-20261127/fidelity/`, con `hard1/` (pagine, letture, resoconti), `set4/` e
  `engines/` (pesi, ambienti, script).
