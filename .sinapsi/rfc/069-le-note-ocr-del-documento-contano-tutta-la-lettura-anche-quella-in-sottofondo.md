# RFC 069 — Le note OCR del documento contano tutta la lettura, anche quella in sottofondo

> Status: **ACCEPTED** — costruita in ec7e3cf (`doc_extract` 0.7.0) · Classification: **LTS REQUIRED**
> Punto 2 di rfc/067 (livello L7: quello che il modello e la persona sanno di una lettura OCR).

## Release criterion
- Comportamento osservabile: dopo ogni batch in sottofondo (`Store.continue_ocr`) e dopo ogni riesame
  (`riesamina_allegato`), le note della scheda riportano i numeri della copertura del documento, non quelli
  dell'allegato:
  - quante pagine sono state lette con OCR;
  - quante sono senza testo;
  - quante non sono riuscite;
  - quante restano da leggere.
- Contratto: `doc_extract` 0.7.0 dice le note OCR dalle pagine (`pages.ocr_notes`). Riconosce anche una frase che ha
  detto lui (`Locale.said`), così chi tiene le note può sostituirle invece di accumularle.

## Context
- **Misura** (07-12, file da 10.000 pagine letto come in produzione, `evals.fidelity long`):
  - alla fine la copertura ha 495 pagine lette con OCR e 34 senza testo;
  - la scheda dice ancora «120 pagine lette con OCR (cifre e nomi da verificare)» e «10 pagine senza testo
    leggibile», i conti della prima fase (OCR_DOCUMENT_SECONDS).
- **Causa.** Le note nascono all'allegato:
  - `_card` mette `_OCR_NOTE` con `extracted.ocr`;
  - `doc_extract` (`pages._counted`, `_scan`) mette `ocr_failed`, `ocr_blank` e `ocr_pending`;
  - `_write_ocr` riscrive solo la nota `ocr_pending`, e le altre restano ferme.
- **Effetto.** La nota `_OCR_NOTE` arriva al modello (`_card_line`, «N pagine lette con OCR: riporta cifre e nomi come
  sono…») e decide `ocr_documents`.
  - Con 120 invece di 495, il modello tratta con cautela solo un quarto delle pagine che dovrebbe.
  - Un documento letto tutto in sottofondo (zero pagine nel tempo dell'allegato) non ha la nota affatto.

## Proposal (com'è stata costruita)
- **Una sola regola, nel modulo.** `doc_extract.pages.ocr_notes(pages, locale)` calcola le note dalle pagine così come
  sono:
  - `unread` → `ocr_pending`;
  - `failed` → `ocr_failed`;
  - `empty` → `ocr_blank`, solo se un'altra pagina scansionata ha testo.

  La usano `read_pdf`, `read_image`, `ocr_pdf` e `ocr_image`, quindi anche `ocr_pdf` e `ocr_image` nominano ora le
  pagine fallite o bianche. `_scan` non scrive più note, e `_counted` non c'è più.
- **Il fascicolo le rifà dalla copertura.** `_ocr_notes(notes, coverage)`:
  - mette `_OCR_NOTE` con le pagine `ocr` in `read` o `uncertain` (`_ocr_read`);
  - aggiunge le note che il modulo ricava dalla copertura;
  - tiene le altre note.

  La chiama `_write_ocr`, sia dopo un batch sia dopo un riesame. `_card` all'allegato usa `_ocr_read` per lo stesso
  conto. `Extracted.ocr` è stato tolto. Restano esclusi i contenitori (.p7m, ZIP), che `_write_ocr` non tocca, come
  oggi.
- **Sostituire, non accumulare.** `Locale.said(key, text)` dice se `text` è la frase `key` con qualunque valore nei
  campi.
  - Un campo di conto (`pages`, `count`, `read`, …) vale solo cifre, raggruppate o no.
  - Così «fax.tiff: 2 pagine…», nota di un file dentro un altro, non è presa per `ocr_failed`.
  - Resta il filtro di `OCR_PENDING` e «Tempo OCR» per le schede salvate prima.
- L'ordine resta quello di oggi: `_OCR_NOTE` per prima, poi gli avvisi.

## Alternatives
- **Contare in `_write_ocr` sommando i batch:** sarebbe un secondo contatore della stessa verità. Una pagina riletta nel
  riesame si conterebbe due volte.
- **Un campo `ocr_notes` separato nella scheda:** cambia lo schema delle schede salvate e non toglie le note vecchie.
- **Riconoscere le note per prefisso fisso:** in italiano `ocr_blank` comincia con il numero. Il modello della frase è
  la sola forma che vale per ogni lingua di `Locale`.

## Decision
Accettata e costruita (ec7e3cf). Il check sull'host è verde sull'albero eec4480892ca: doc_extract 211 test, server 1786.
- `test_the_ocr_notes_count_the_whole_reading_the_backgrounds_included` legge un PDF di 4 pagine, tutte lasciate al
  sottofondo, con un motore che dà letta, vuota, fallita e letta. Dopo ogni batch le note sono quelle della
  copertura, e il riesame della pagina fallita le aggiorna.
- `test_the_notes_of_a_later_reading_are_said_again_from_the_pages_as_they_stand` (doc_extract) e
  `test_a_sentence_is_known_again_whatever_values_fill_it` provano il modulo.
- `evals.fidelity long score` riporta `notes_match_coverage`, cioè se le note della scheda sono quelle che la copertura
  produce. Il test del banco lo verifica sul file lungo.

## Consequences
- Test che la smentirebbe: un PDF con pagine lasciate al sottofondo, letto fino in fondo da `continue_ocr`, ha note
  i cui numeri non sono quelli della copertura; oppure una nota compare due volte.
- La produzione è ancora il server di novembre: la correzione arriva con il rilascio (rfc/064).
