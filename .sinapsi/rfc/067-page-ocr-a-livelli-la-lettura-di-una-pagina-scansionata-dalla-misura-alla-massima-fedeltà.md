# RFC 067 — page_ocr a livelli: la lettura di una pagina scansionata dalla misura alla massima fedeltà

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**
> Risponde alla domanda del 07-12: in che ordine mettere i livelli di un sistema OCR, e se ha senso confrontare 2-3
> letture della stessa pagina.
> I passi sono rfc/068 (tagli e strisce), rfc/069 (note), rfc/070 (layout V4) e rfc/071 (forme impossibili), tutti
> misurati e decisi l'08-12. Resoconto: `src/reports/docs/ocr-livelli-2026-12-08`.

## Release criterion
- **Contratto pubblico di `page_ocr`.** Cresce solo per aggiunta: campi in coda con default, impostazioni il cui
  default lascia la lettura di oggi. Ogni passo ha la sua versione e una nota nel README.
- **Comportamento osservabile.** Una pagina scansionata esce `read` solo se nessun livello ha un segnale contro,
  altrimenti `uncertain`, `failed` o `empty`. Mai `read` con parole mancanti.
- **Runtime:** un server del modello OCR (llama-server) e il layout nel worker `daylex-ocr`, come oggi.

## Context — cosa hanno detto le misure (07-08/12, percorso di produzione, dati sintetici)
**I banchi.**
- **set4:** il quotidiano.
- **hard1:** 147 pagine e 4263 chiavi, con fax, storte, timbri, foto, pieghe e sbiadite.
- **extreme1:** 6090 chiavi, con matrice ad aghi, inchiostro trapassato, poca luce, filigrana, JPEG 10, capovolte…
- **Tabelle dense:** `probe_e`, tabelle su una pagina; `probe_g`, le 84 pagine-tabella di hard1.
- **dm1:** la matrice ad aghi preparata.
- **long:** un file da 10.000 pagine.

I confronti usano McNemar esatto sulle chiavi.

| Tecnica | Risultato | Esito |
|---|---|---|
| Motore: MiniCPM-OCR 1.0 contro PaddleOCR-VL 1.6, TeleOCR | hard1 97,98% contro 94,70% e 92,40-94,96%, p < 1e-20 | MiniCPM resta |
| Secondo motore come controllo incrociato | prende meno di metà degli errori silenziosi, segna pagine giuste | no |
| Logprob dell'OCR come segnale | non separano gli errori | no |
| TTS dell'SDK (Jev, best-of-4) | AUROC 0,82 / 0,91; regioni sbagliate 175 → 173, 197 → 189 | no: 4,7× calcolo |
| | chiavi: 6 contro 4 (p = 0,75), 21 contro 12 (p = 0,16) | |
| Layout V4 + deform (rfc/070) | extreme1 +0,59 punti, p = 0,00035; valore 63 → 59; forma su hard1 +12 | sì, 0.5.0, deroga |
| Segnale del taglio (rfc/068 §1) | le 4 tabelle dense tagliate a 8192 token escono `uncertain`, non `read` | sì, 0.4.0 |
| Slot da 12288 (rfc/068 §2) | finisce le tabelle, ma 3 illeggibili (≤ 142/740) diventano `read` | no |
| Strisce di una regione tagliata (rfc/068 §3) | sintetiche 1220 → 2597/2600; reali 3331 → 3270, 45 mancanti dette `read` | no |
| | su CPU 137-145 s di strisce, oltre i 180 s della pagina con la lettura intera | |
| Controlli deterministici (`doc_extract` 0.5.0) | set4: alterati silenziosi 3 → 1 | sì |
| Forme impossibili (`doc_extract` 0.8.0, rfc/071) | silenziosi hard1 43 → 32, extreme1 80 → 59, dm1 246 → 186; 0 falsi | sì |
| Note della lettura in sottofondo (rfc/069) | la scheda del file lungo diceva 120 pagine OCR invece di 495 | sì, 0.7.0 |
| Matrice ad aghi: sfocatura r = 2 | 49,3% → 63,4%, silenziosi 44 → 29 | solo come rilettura |
| File da 10.000 pagine | testo incorporato 276.056 chiavi al 100%; strane 99,67-100% | regge |
| | scansioni 95,60% contro 95,50% lette da sole; bianche 0/34 con testo | |
| | 59 min su GPU per 495 pagine OCR, 6,3 GB al massimo | |

Su CPU, come in produzione (8 thread), una pagina-tabella densa si legge come su GPU, in 80-100 s invece di 14-15, e
una tagliata resta `uncertain`. La prima misura su CPU (`failed` a 188 s) aveva il server a un thread: la coda
esportava `OMP_THREAD_LIMIT=1` per il client del layout e il llama-server lo ereditava.

## Proposal
### 1. I livelli, in quest'ordine
| Livello | Cosa fa | Dove vive | Stato |
|---|---|---|---|
| L0 strato di testo | il testo incorporato, se usabile; OCR solo dove manca o è falso | `doc_extract.pages` | su master |
| L1 geometria | pagina dritta (orientamento + voto delle righe), scala limitata | `page_ocr` (SDK), `doc_extract` | su master |
| L2 layout | regioni e ordine di lettura: V4 + deform | `page_ocr` | 0.5.0 (rfc/070) |
| L3 riconoscimento | MiniCPM greedy, prompt e budget degli autori per elemento; slot 8192 | `page_ocr` + server | 12288 respinto |
| L4 completezza | regioni non risposte, tagliate; pagina vuota | `page_ocr` → worker | 0.4.0 (rfc/068) |
| L5 verifica | cifre di controllo, IBAN, codice fiscale, date, raggruppamenti, riferimenti | `doc_extract.identifiers` | 0.8.0 (rfc/071) |
| L6 rilettura mirata | solo le regioni segnate da L4/L5 | `page_ocr` (opt-in) | strisce respinte |
| L7 la persona | pagina `uncertain`, note giuste per il modello e chi legge | fascicolo | 0.7.0 (rfc/069) |

**Ogni livello lascia un segnale, mai una correzione indovinata.**
- Un livello che non è sicuro passa la pagina come incerta a quello dopo, e L7 è l'ultima parola.
- Lo slot da 12288 e le strisce lo hanno mostrato: un limite tolto senza un altro segnale trasforma una pagina
  illeggibile o incompleta in una letta.

### 2. Il confronto tra letture: quando ha senso
- **Ovunque, no.** Due o tre letture della stessa pagina (altri motori, campioni TTS) costano 2-5 volte e non cambiano
  le chiavi in modo significativo. Il voto tra letture non sa quale sia giusta.
- **Dove un livello segnala, sì,** come rilettura con un verificatore che decide.
  - La tabella tagliata riletta a strisce vale se le righe tornano e i totali quadrano.
  - La cifra di controllo fallita riletta vale se la cifra ora torna.
  - Il verificatore è deterministico (L5), non un secondo modello. Senza di lui la rilettura non entra: è il caso delle
    strisce.

### 3. Chi possiede cosa
- **`page_ocr`:** l'adattatore di MiniCPM-OCR e del suo SDK.
  - Possiede le regioni, i segnali per regione (`unread`, `cut`) e, opt-in, una rilettura di una regione segnata: ha
    lui i ritagli e il server.
  - Nessuna politica: limiti e lingua sono del chiamante.
- **`doc_extract`:** strato di testo, rendering, verifica deterministica, note. Non conosce il motore (`Engine`).
- **Server (`ocr_worker`, `fascicolo`):** lega limiti, slot, scadenze e batch; traduce i segnali in stati e note.
- **`evals.fidelity`:** l'harness generale. Ogni banco passa dal percorso di produzione; ogni livello nuovo si misura
  lì.

### 4. Il contratto di page_ocr, passo per passo
- 0.4.0 `Page.cut` (rfc/068 §1).
- 0.5.0 `Settings.layout_deform` (rfc/070).
- Nessuna rilettura opt-in finché L6 non ha un verificatore (rfc/068 §3).

### 5. Ordine di lavoro
| Passo | Stato |
|---|---|
| 1. rfc/068 §1, il segnale del taglio | fatto 08-12 |
| 2. rfc/069, le note | fatto, doc_extract 0.7.0 |
| 3. rfc/068 §2, lo slot | misurato e respinto 08-12 |
| 4. rfc/070, revisione degli errori e decisione | accettato con una deroga, page_ocr 0.5.0 |
| 5. L6, strisce sulle sintetiche, sulle reali e su CPU | respinte 08-12; la sfocatura resta solo misurata |
| 6. L5, virgole, IBAN, codice fiscale e date | fatto, doc_extract 0.8.0; mesi e totali aperti |
| 7. Rilascio con il server, in rfc/064 | lo decide l'utente |

### 6. Il cancello di ogni livello
Un livello entra se, sul percorso di produzione:
- le chiavi esatte non peggiorano su set4, hard1 ed extreme1 (McNemar, p < 0,05);
- gli errori silenziosi non aumentano, rivisti uno per uno;
- il file lungo tiene il testo incorporato al 100% e nessuna pagina bianca riceve testo;
- il tempo per pagina resta nel budget di `PAGE_TIMEOUT_S`.

## Alternatives
- **Voto tra più motori o campioni su ogni pagina:** misurato sopra, non paga.
- **Correggere il testo con un modello linguistico:** inventa cifre plausibili, il contrario di un segnale.
- **Addestrare MiniCPM-OCR su pagine legali sintetiche:** ricerca, non ora.
  - I residui (cifre del fax, una O fra cifre) sono pochi e in parte ambigui per costruzione.
  - Si riapre se L5 non basta.

## Decision
- L'ordine dei livelli e il cancello del §6 sono quelli con cui sono entrati o sono stati respinti i passi di
  rfc/068-071.
- Una deroga al cancello: rfc/070 aumenta gli errori di forma su hard1 (+12, punteggiatura e abbreviazioni con il
  numero intatto). L'utente la conferma prima del rilascio.

## Consequences
- Il resoconto con script, manifest e impronte delle misure del 07-08/12 è
  `src/reports/docs/ocr-livelli-2026-12-08`.
- Test che la smentirebbe: un livello adottato che, rifatti i banchi, peggiora le chiavi o aumenta i silenziosi.
