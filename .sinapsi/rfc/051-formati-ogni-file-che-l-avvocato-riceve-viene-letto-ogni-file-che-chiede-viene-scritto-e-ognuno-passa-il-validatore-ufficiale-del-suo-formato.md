# RFC 051 — Formati: ogni file che l'avvocato riceve viene letto, ogni file che chiede viene scritto, e ognuno passa il validatore ufficiale del suo formato

> Status: **ACCEPTED** (20-11) · Classification: **LTS REQUIRED**
> Origine: richiesta dell'utente del 20-11, dopo l'audit. Tre indicazioni:
> - "supportati assolutamente qualsiasi tipo di file";
> - generare .md, .txt, Excel, Word e PDF che si aprano in qualunque applicazione ufficiale;
> - nessun limite per utente; poi, nella stessa giornata: fascicoli anche oltre 10.000 pagine.

## Release criterion
Contratto pubblico (`export_file`, l'elenco dei formati leggibili generato nell'app, l'upload a pezzi) e comportamento
osservabile:
- ogni file scritto passa in CI il validatore ufficiale del suo formato;
- ogni formato dichiarato leggibile ha un test con un file vero;
- un PDF di 10.000 pagine entra nel fascicolo per intero.

## Context
Misurato il 20-11 su produzione ed3ca33f5bbd e app b2001.

**Lettura** (server, `casefile/fascicolo.py` `extract`): oggi legge PDF (testo e OCR), immagini (OCR), DOCX
(`casefile/ooxml.py`), testo e buste .p7m.
- Ogni altro ZIP (XLSX, PPTX, ODT, ODS) finisce nel lettore DOCX e torna "DOCX danneggiato".
- .doc, .xls, .rtf e .msg non sono letti; .eml, .html e .xml sono letti come testo grezzo.
- Il lettore DOCX era quadratico sui `w:p` annidati (402 byte, 9 s) e non rifiutava i DTD: corretto in R0a.
- Nessun limite sugli ZIP annidati. PDFium gira nel processo del server.

**Fascicoli grandi.** Un PDF testuale di 10.000 pagine (8,5 MB):
- oggi sono lette solo le prime 5000 pagine, in 11,8 s; `Store.add` 15,1 s; RSS di picco 169 MB;
- limiti: 40 MB per file, 5000 pagine, OCR 900 s per documento;
- il file viaggia in base64 dentro un JSON, ed è conservato come BLOB in SQLite, due volte se PDF (limite SQLite 1 GB);
- l'app scarica l'originale intero per mostrarne una pagina, con 30 s di timeout.
Un fascicolo scansionato di 10.000 pagine pesa da 0,5 a 3 GB, e all'OCR (2 worker) servono ore.

**App:** il selettore accetta pdf, p7m, docx, txt, png, jpg (`attachment_files.dart`), lista scritta a mano.
**Scrittura:** solo PDF, dal PaperDocument, con `pdf` 3.13.1; non dichiara PDF/A.

**Regole da rispettare** (fonti secondarie, accettate dall'utente; da riscontrare sul testo ufficiale):
- **PCT**, specifiche DGSIA del 7-8-2024, in vigore dal 30-9-2024:
  - atto principale e procura: PDF o PDF/A nativi, con selezione e copia permesse e nessun elemento attivo; firmati
    CAdES o PAdES;
  - allegati: PDF/PDF-A, RTF, TXT, XML, HTML, JPEG, TIFF, GIF, DICOM, audio/video, EML, MSG, ZIP/RAR/ARJ;
  - limiti: busta 60 MB, documento 52 MB.
- **PAT:** atto in PDF nativo testuale firmato PAdES; il CAdES non è ammesso per l'atto principale.
- **PTT** (SIGIT): solo PDF/A-1a o PDF/A-1b; dal 4-6-2026 50 MB per file, 50 file e 100 MB per deposito, nome di al
  più 100 caratteri.
- **AgID**, Linee guida sul documento informatico, Allegato 2: PDF/A, OOXML, ODF, XML, TXT, CSV, HTML, EML.

**Un PDF/A-1b soddisfa insieme PCT, PAT e PTT: è il profilo comune.**

## Proposal
### Principi
1. Ogni formato ha UN lettore (server) e al più UN scrittore (app).
2. I formati leggibili li dichiara il server; `gen_dart` li genera nell'app, come `tool_specs`.
3. "Compatibile" significa che un validatore lo conferma:

| Formato | Profilo | Prova |
|---|---|---|
| PDF | PDF/A-1b, testo estraibile; niente cifratura, JS, trasparenze | veraPDF, profilo 1b |
| DOCX, XLSX | ISO/IEC 29500 Transitional, come scrive Word | Open XML SDK, Office 2019, zero errori |
| ODT, ODS | ODF 1.3 | ODF Validator + conversione LibreOffice |
| RTF, HTML | RTF 1.9 / HTML5 autonomo | conversione LibreOffice |
| CSV | RFC 4180, UTF-8 con BOM, `;`, CRLF | modulo csv |
| TXT, MD | UTF-8 (CRLF per TXT); CommonMark + tabelle GFM | decodifica stretta |

4. Andata e ritorno: ogni file scritto viene riletto, e il testo deve coincidere con il documento.
5. Nome del file: al più 100 caratteri, solo caratteri ammessi da Windows e dai sistemi di deposito.

### Lettura (server)
- **R0** — base sicura:
  - il tipo dal contenuto (firma magica, poi la parte principale o `mimetype`), l'estensione solo come indizio;
  - XML senza DTD, a passata unica e iterativo; ZIP con limiti su voci, byte, rapporto e annidamento (4 livelli);
  - R0b: ogni lettore in un processo figlio con tempo e memoria massimi; PDFium esce dal processo del server.
- **R1** (stdlib): XLSX, PPTX, ODT/ODS/ODP, EML con allegati, ZIP, HTML, RTF, XML/FatturaPA, CSV.
- **R2** (dipendenze approvate): MSG (olefile), DOC/XLS/PPT con LibreOffice headless isolato, HEIC (pillow-heif),
  .tsd/.m7m.
- Audio, video e DICOM: conservati, segnalati come non letti.
- Un allegato di un'email o di uno ZIP è una sezione del documento che lo contiene («— allegato: nome —»). Una busta
  con un solo file (.p7m, .tsd, HEIC, il PDF di LibreOffice) è quel file, pagina per pagina.
- L'OCR in sottofondo riapre solo un PDF dato com'è (`coverage.resumable`); le pagine lasciate dalla scadenza dentro
  un altro file sono dette non lette, con il rimedio: caricare quel PDF da solo.
- **Contratto:** `formats.ATTACHABLE` (estensione → tipo) è l'unico elenco; `gen_dart` lo scrive nell'app
  (`attachableMediaTypes`), per selettore e trascinamento.

### Fascicoli grandi
- **Upload a pezzi**, rotte nuove, retrocompatibili:
  - `POST /v1/sessions/{id}/uploads` {name, mimeType, size} → {id, received, chunkBytes};
  - `PUT …/uploads/{uid}?offset=N`, byte grezzi, al più 8 MiB per pezzo → {received};
  - `POST …/uploads/{uid}/complete` → la scheda; un pezzo fuori posto torna 409 con `received`, da cui l'app riprende;
  - la rotta base64 resta per le app installate, con il suo tetto (64 MiB, `MAX_INLINE_FILE_BYTES`).
- **2 GiB per file, 50.000 pagine per documento.**
- Gli originali stanno su disco nel fascicolo (`files/<sha>`), non più come BLOB, che si leggono ancora; PDFium apre
  il PDF dal percorso e legge a richiesta.
- **OCR oltre la scadenza:** il documento entra con il testo nativo e l'OCR fatto in 900 s; il resto continua in
  sottofondo a lotti, alternati agli altri upload, e aggiorna la scheda. La cancellazione lo ferma.
- Il visore chiede `/source/file?page=N`: la sola pagina; senza `page`, il file intero in streaming.
- **Tetti globali, mai per avvocato:** i corpi grandi prenotano la loro lunghezza da un budget globale di byte in
  volo (oltre, attendono, poi 503); la lettura attende il turno; un upload che lascerebbe il disco sotto la riserva è
  rifiutato prima di iniziare.

### Scrittura (app)
**Nell'app**, dal PaperDocument: i documenti restano offline e li modifica solo l'app; dal server arrivano le azioni,
a scaglioni.
- **W1 — PDF/A-1b:** XMP pdfaid, OutputIntent sRGB, font incorporati, nessuna trasparenza; misurato con veraPDF.
- **W2 — DOCX, ODT, RTF, TXT, MD, HTML** in `features/document/export/`: i blocchi diventano stili veri; metadati.
- **W3 — XLSX, ODS, CSV** dalle tabelle: un foglio per tabella (più «Testo» per il resto), celle tipizzate (numeri,
  importi, date, percentuali); nel CSV le celle che iniziano con `= + - @` sono neutralizzate.
- **Contratto:**
  - `export_file(format)` sta nella lista comune degli strumenti: il prefisso del prompt resta uno per tutti;
  - `tools.EXPORT_FORMATS` è l'unico elenco; l'app lo riceve nell'enum dello strumento, e un test tiene uguale il suo
    `ExportFormat`;
  - ogni run dichiara in `exportFormats` i formati che la sua app scrive (un nome sconosciuto è ignorato);
  - il gate `format` rifiuta un formato non dichiarato. Un'app installata non ne dichiara: resta a `export_pdf`, e il
    modello chiede di aggiornarla;
  - il gate `exported` (rifiuto `IDLE`) rifiuta la stessa esportazione finché nessuno strumento ha modificato il
    documento;
  - la verifica linguistica vale per ogni esportazione, e protegge latino giuridico, titoli e abbreviazioni solo
    nell'espressione intera (`document_review._LEGAL_LATIN`, `_ABBREVIATIONS`); il file entra in ExportedFiles;
  - è una modifica del prompt: eval prima del rilascio.

## Alternatives
- **Scrivere sul server:** il documento sta nell'app, e servirebbe un trasferimento di binari. Respinta.
- **Convertire tutto in PDF con LibreOffice:** ~500 MB e un parser enorme esposto a file ostili; solo per i formati
  binari (R2).
- **PDF/A-2b:** ammette trasparenze, ma la giustizia tributaria chiede 1a/1b.
- **OOXML Strict:** meno applicazioni lo aprono, e Word scrive Transitional.
- **Alzare solo i limiti della rotta base64:** un file da 2 GB diventerebbe 2,7 GB di JSON e più copie in memoria,
  contro MemoryMax=8G.
- **Tetti per avvocato:** respinti dall'utente; un avvocato carica spesso molti documenti grandi insieme.
- **Offrire `export_file` solo alle app che lo dichiarano:** due liste di strumenti, due prefissi in cache. Respinta.
- **Ogni allegato di una PEC o di uno ZIP come documento a sé:** le citazioni di pagina resterebbero esatte, ma il
  fascicolo cambierebbe forma (numeri, limiti, schede) per ogni contenitore. Rinviata.

## Decision
Accettata dall'utente il 20-11:
1. scrittura nell'app;
2. PDF/A-1b come profilo predefinito;
3. Java (veraPDF, ODF Validator) e LibreOffice sulla macchina di sviluppo, per i test;
4. le dipendenze di R2;
5. tetti globali e fascicoli oltre 10.000 pagine;
6. le regole dei tribunali sopra.
Eval prima del rilascio del server.

## Consequences
- **Il test che la smentisce:** un file generato che il suo validatore rifiuta, un formato dichiarato leggibile
  senza test, o un PDF di 10.000 pagine letto a metà.
- **Ordine:** R0 → fascicoli grandi → W1-W3 + contratto → R1 → R2 → R0b; ogni fase si rilascia da sola.
- **Host:** LibreOffice headless (`libreoffice-{writer,calc,impress}-nogui`, da `deploy/install.sh`) e spazio disco
  per i fascicoli grandi; `deploy/requirements.lock` per olefile e pillow-heif (wheel cp314 dell'host).
- **Prova manuale:** "si apre in Word senza riparazione" si conferma a mano, a ogni rilascio.
- **Misura prima del rilascio (21-11)**, sul candidato 8bb19a03eb91 in staging (porta 8798) contro la produzione
  ed3ca33f5bbd in staging (8797), stesso modello, `run_evals --repeat`:
  - tutti gli scenari: baseline 43/52 perfetti e 387/420 controlli; candidato 50/52 e 414/420;
  - solo gli scenari comuni: 43/48 e 373/394 contro 46/48 e 388/394;
  - i due scenari nuovi `esporta_word` e `scadenze_excel`: 8/8 perfetti, 52/52 controlli;
  - `intent_stress --runtime`, principale e holdout: nessuna ammissione né fermata sbagliata, su entrambi i lati;
  - le due esecuzioni restanti fallite non sono regressioni. `diffida_iban` dimentica l'IBAN anche nella baseline.
    `parere_caparra` si ferma talvolta senza documento: 1 volta su 8 la baseline, 2 su 10 il candidato
    (sonda a 6 ripetizioni per lato: 1/6 contro 0/6).
  - La misura ha trovato tre difetti, corretti prima del rilascio:
    - il latino giuridico e le abbreviazioni («pro tempore», «sig.ra») bloccavano ogni esportazione che li conteneva,
      anche in produzione dal 04-11;
    - un'esportazione ripetuta: l'app chiedeva di nuovo dove salvare lo stesso file (gate `exported`);
    - WhatsApp, rimosso, entrava ancora come run intero invece di fermarsi all'accoglienza
      (`capability._MISSING_OPERATIONS`).
- **Rilascio server (21-11, 03:13:35 UTC)**: fafc97d, SOURCE_SHA 35e14f3604b3; LibreOffice 26.2.6 nogui, olefile
  0.47 e pillow-heif 1.8.1 installati sull'host. La misura sopra era su un candidato aggiornato file per file, al quale
  mancavano tre file di lettura (8bb19a03eb91): rimisurato sul commit esatto, 48/52 e 398/420; sugli scenari comuni
  44/48 e 372/394 contro 43/48 e 373/394 della produzione, con prompt di dimensione identica. Ogni lettore provato con
  il vero LibreOffice nel sandbox dell'unità di produzione (.doc/.xls/.ppt in 0,2-0,3 s).
