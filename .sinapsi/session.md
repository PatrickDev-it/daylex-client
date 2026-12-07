# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (138 lines, ~4462 tokens) to archive/session-0030.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0030.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0030.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-07T13:20 -->
## 2026-12-07T13:20 — Revisione critica in sola lettura di moduli, harness, browser, ricerca e valutazioni contro i migliori progetti open source

Obiettivo: su richiesta dell'utente, mettere in dubbio ogni strumento e braccio di Daylex (copertura dei casi non visti,
affidabilità, generalità, pulizia) confrontandolo con i progetti open source più avanzati. Nessun codice cambiato.
Metodo: cinque revisori in parallelo, in sola lettura e senza esecuzione:
- doc_extract e OCR contro Docling, Marker, MinerU, Tika, MarkItDown e olmOCR;
- agent_providers contro LiteLLM, pydantic-ai, any-llm e OpenAI Agents SDK;
- embedded_browser contro flutter_inappwebview, Playwright e browser-use;
- harness e tool contro OpenAI Agents SDK, LangGraph, pydantic-ai e MCP;
- ricerca ed eval contro bm25s, BGE-M3 con reranker, inspect-ai e ALCE.
Ho poi riletto io ogni difetto grave nel codice. Uno dei revisori ha tentato un `python3 -c`, bloccato dal classificatore: non è girato nulla.
Confermati leggendo il codice (nulla eseguito):
- bridge del browser senza autenticazione: `window.__embeddedBrowser` è globale, gli id `capture-N` sono prevedibili e `onMessage` si fida di ogni messaggio;
- "art. N c.p.c" senza punto finale viene risolto come c.p. (catalog.py:47,53);
- un tool scaduto viene dichiarato fallito senza rilettura (dispatch.py:345), con il rischio di una doppia applicazione;
- `lean` non compare in runs, admission, intents, legal o casefile: le regex sulla richiesta restano attive (rfc/063);
- pages.py:242-253 non ha un `except` per pagina e formats.py:505-508,520-522 rilancia le eccezioni: il README promette "never raises";
- `ProviderError` non viene mai letto nel server, `Planner.plan` riduce tutto a `PlanningError` e `ClaudeCodeLogin` restituisce "" quando la risposta è un errore;
- `untrusted` di web_search viene scartato da `compact_tool_result`.
Trasversali: nessuna licenza, nessuna CI per server e moduli, nessun py.typed né type checker, extras con pin `==`, page_ocr fuori da ruff.
Rimane aperto: tutte le correzioni attendono la scelta dell'utente. L'elenco con le priorità è nell'handoff.

<!-- sinapsi:entry 2026-12-07T16:45 -->
## 2026-12-07T16:45 — Fedeltà dell'estrazione documenti: banco sintetico di 4060 token chiave sul percorso di produzione, esatti dal 71,67% (ibrido) al 99,0-100% per variante, 0 mancanti; doc_extract 0.4.0 e page_ocr 0.2.0 non committati né in produzione

Obiettivo, richiesta dell'utente del 07-12: prima del 9B, la massima fedeltà di ogni strumento che legge documenti
(tabelle, cifre, articoli, un solo carattere sbagliato). Metodo: misurare, correggere, rimisurare.
Banco: src/server/evals/fidelity.py (make/read/score), 14 documenti sintetici × 10 varianti = 140 file e 4060
token chiave. Percorso di produzione: fascicolo.extract → doc_extract → page_ocr (PP-DocLayoutV3 + MiniCPM-OCR su
llama-server CPU), con identifiers.verified.
Correzioni:
- doc_extract 0.4.0:
  - marchi rialzati in apice in PDF, DOCX, RTF e ODT (marks.py, soglia 0.9 in pages.py);
  - un PDF con testo invisibile va all'OCR (invisible_text);
  - numeri di elenco Word e ODT (stili list e outline);
  - arrotondamento Excel; decimali delle e-fatture;
  - identifiers: IBAN, CF e P.IVA con look-alike solo se il checksum regge; GROUPED_FIGURE ("8.438.20") segnalato,
    mai rimesso.
- page_ocr 0.2.0:
  - il LaTeX inline del motore ($^{1}$, n$^{\circ}$, H$_{2}$O) diventa il suo carattere Unicode; uno span senza
    corrispondenza resta com'è;
  - doc_gate=False, così una pagina di una sola tabella ruotata viene raddrizzata (serve sempre il voto delle righe).
- fidelity.py: il CER calcolato solo sulle righe vere (le righe di tabella sono già tra le righe).
Misura finale (set4, src5, 140/140 file):
- variante: clean, hybrid, lowres, native, photo, rotated, scan e scanpdf 100%; copy 99,75%; fax 99,01%;
- righe di tabella 90/90 ovunque; 0 mancanti; 0 cifre e date fantasma; CER ≤ 0,014;
- baseline: hybrid 71,67% (110 silenziosi, righe 24/90), native 98,52%, note 89,5%, IBAN CIN 0 ×8.
Restano 5 alterati:
- 2 importi fax "8.438.20⁴" segnalati (flag 2/14);
- 3 riferimenti silenziosi: "D.Lys." e "DLgs." su fax, "2271-his" su copy.
Controlli: `python check.py --host trainer` exit 0 (moduli 194, server 1781 passati e 1 saltato, ruff ok, tripwire 0).
Host ripulito: restano $F/set (baseline), set4, src5, reports/, fidelity_read.sh.
Aperto: tolleranza D.Lgs/bis (flag o RFC), refusi di parola del modello OCR, rilascio dei due moduli in produzione.

<!-- sinapsi:entry 2026-12-07T17:18 -->
## 2026-12-07T17:18 — Commit del banco di fedeltà; doc_extract 0.5.0 segnala i riferimenti normativi a un carattere da uno noto (silenziosi 3→1); i logprob dell'OCR non distinguono gli errori; deploy dei moduli bloccato: la produzione è il server di novembre

Obiettivo: eseguire in ordine i passi consigliati dopo la ricerca sui sistemi OCR open source.
1) Commit e deploy dei moduli separati dal 9B.
   - Commit 4a6fc59 (banco di fedeltà, doc_extract 0.4.0, page_ocr 0.2.0, server).
   - Deploy non fatto: la produzione gira il server di novembre (source 5d72f152bf6e, backup più recente
     workflow-20261112), senza doc_extract, agent_providers e servizio OCR MiniCPM (/opt/daylex/ocr assente,
     daylex-ocr-model spento). Rilasciare i moduli vuol dire rilasciare il server di master, cioè rfc/064: serve una
     scelta dell'utente.
2) doc_extract 0.5.0 (commit c59bc9d): LEGAL_REFERENCE entra in ITALIAN.
   - Segnala, senza mai correggerli, una sigla d'atto prima di numero/anno, un suffisso d'articolo o un codice puntato
     dopo l'articolo che stanno a un carattere da uno noto.
   - Confronta solo le lettere, quindi "DLgs." è D.Lgs.; le altre sigle (Dir., D.P.G.R., D.R., cpv) sono note come
     scritte.
   - Test: 5 segnalati e 3 testi lasciati stare. Il docstring di fascicolo._worker è aggiornato.
   - check.py --host trainer: exit 0 (moduli 202, server 1781 + 1 saltato, ruff, tripwire 0).
   - Ricalcolo su set4 con le letture salvate: alterati silenziosi 3→1, 2 pagine in più `uncertain` (entrambe con
     l'errore), nessuna pagina letta giusta segnalata.
   - Resta "DLgs.", che Library.norms_in legge comunque come D.Lgs. 231/2002.
3) Probe dei logprob (unità daylex-ocrprobe, CPU, flag di produzione, proxy tra page_ocr e llama-server).
   - 52 richieste su 52 con logprob pre-campionamento, anche con draft-dspark.
   - Errori: "ys" in D.Lys. p=0,9985, "-h" 0,9922, punto decimale ≈1,0, "L" in DLgs. 0,793.
   - Una soglia a 0,793 segnala già il 2,9% dei token giusti e 35 regioni su 52: non è un segnale utile.
4) Banco più difficile e confronto con TeleOCR/PaddleOCR-VL: non iniziato. Spazio libero sull'host 76 GB contro la
   soglia di ~69.
