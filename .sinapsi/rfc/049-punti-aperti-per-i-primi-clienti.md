# RFC 049 — Punti aperti per i primi clienti

> Status: **PROPOSED** · Classification: **FUTURE RELEASE**

Da `docs/rfc/RFC-0001-punti-aperti-primi-clienti.md` (creato il 2026-10-05, "aperto"), spostato qui il 2026-11-19
(rfc/048) senza riverificare i punti. Molti sono stati ripresi o superati dopo: Qwen3.8-27B al posto del 14B, chiavi
`dlx_` per avvocato, api.daylex.it con TLS, recupero ibrido (rfc/029), pagine del PDF divise (PageFitter).

## Release criterion
observable behaviour: un punto si chiude quando il suo criterio è verificato, non quando il codice è scritto.

## Context
La scansione del codice e l'introduzione del fascicolo (5/10) hanno lasciato punti noti ma non fatti. P0 prima di
nuovi clienti, P1 nelle settimane successive, P2 dopo. Già fatto allora: fascicolo per chat (PDF, OCR, `.p7m`, docx,
txt; schede; due strumenti per cercarlo e rileggerlo; "(doc. N)"; note riservate mai usate), 81–83 fatti su 84 in
quattro conversazioni parallele, regressione 23/24, allegati caricati appena scelti, stile unico dei menu.

## Proposal
### A. Documenti e app
- A1 (P0) PDF su più fogli: ogni pagina logica tagliata a un A4 (`ClipRect`); `pw.MultiPage`, poi via il limite di 500
  parole per pagina. Criterio: un atto di 3.000 parole esce intero, un test lo verifica.
- A2 (P0) Stile da atto (serif 12 pt, interlinea 1,5, margini 2,5 cm, "pag. X di Y", firma) e contatore dei limiti del
  DM 110/2023. Criterio: un avvocato approva il PDF.
- A3 (P1) Respinto `create_document`, gli `add_page` falliscono e la bozza si perde (14 volte). Criterio: zero.
- A4 (P1) Vista del fascicolo nell'app (gli endpoint `GET`/`DELETE /v1/sessions/{id}/attachments` esistono).
- A5 (P2) Nastro di overflow per ~0,2 s attraversando i 760 px. A6 (P2) allegati `.eml`/`.msg`, xlsx, doc.

### B. Sicurezza e privacy
- B1 (P0) Un token per studio: oggi chi conosce l'id di una chat altrui ne legge il fascicolo. Criterio: 404.
- B2 (P0) Conservazione 30 giorni (`FASCICOLO_TTL_DAYS`), confermata e scritta nell'informativa.
- B3 (P0) Esposizione pubblica al posto di un `ssh -N -L` a mano: TLS, riconnessione da sola.
- B4 (P1) Bozze dei clienti per l'addestramento solo con consenso esplicito.

### C. Ricerca nelle fonti (allora: articolo giusto nei primi 4 in 7 casi su 12)
- C2 (P1) ~200 coppie "domanda → articolo" e uno script di misura: la misura di ogni passo. C1 (P1) articoli vicini
  accanto al risultato (≥ 10/12). C3 (P1) articoli divisi per comma, l'articolo resta l'unità di citazione. C4 (P1)
  BM25 + bge-m3 + bge-reranker-v2-m3 al posto dei temi regex.
- C5–C8 (P2) il modello propone e la biblioteca verifica; rinvii interni seguiti; vigenza del c.p.c. per data dei
  fatti; EUR-Lex e archivio dello studio isolato, SentenzeWeb escluso.

### D. Modello (allora il 14B)
- D1 (P1) temperatura 0,3–0,4 per gli atti. D2–D5 (P2) embedding allenati su domande generate, QLoRA/DPO da coppie dei
  log su GPU noleggiata, modello piccolo per la controparte, "thinking" solo per i pareri.

### E. Valutazione e qualità
- E1 (P0) almeno 5 casi nuovi scritti da un avvocato, mai usati per tarare.
- E2 (P1) art. 1495 c.c. e perizia mancanti in parte degli atti (≥ 95% su `fascicolo_e2e --parallel 4`, tre volte).
- E3 (P1) 60–290 s per turno con 4 atti in parallelo: mediana sotto 120 s.
- E5 (P1) ~1 risposta su 3 afferma che una sentenza "non è stata superata": 10/10 devono rimandare alla verifica.
- E8 (P1) "nei termini" con PEC 20 giorni dopo un termine di 8: controllo che fa riscrivere, 10/10 su `analysis_e2e`.
- E4, E9 (P2) `relazione_nuova_udienza` instabile; scheda Norme +20–40 s. E6, E7 chiusi il 5/10 (allegati ignorati
  nelle chat lunghe, storico capovolto): mancano uno scenario di 14 turni e uno end-to-end dal client.

### F. Fascicolo
- F1 (P1) produzioni numerate senza buchi (le note riservate le saltano). F3 (P1) limiti 40 MB, 300 documenti, 800
  pagine provati sui fascicoli veri, con un messaggio chiaro. F2 (P2) rilettura per alias (la copia `.p7m`).

### G. Norme spiegate e analisi del caso (introdotte il 5/10)
- G1 (P1) fascicoli di 100+ pagine in più passate (l'analisi legge ~18.000 caratteri). G2 (P1) confronti tra date
  nelle strategie controllati in modo deterministico. G3 (P1) casi di altre materie per `analysis_e2e`.

## Alternatives
Nessuna: è un elenco di punti, non una scelta.

## Decision
Ordine di allora: A1, A2, B1, B2, B3, E1 prima del primo studio; poi A3, A4, C1–C4, D1, E2, E3, F1, F3; poi il resto.

## Consequences
Da rivedere punto per punto contro rfc/025–048 e chiudere con `archive_doc`: l'elenco del 5 ottobre non descrive più
il prodotto, e un punto chiuso altrove non deve restare aperto qui.
