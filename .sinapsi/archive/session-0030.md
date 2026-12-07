# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (142 lines, ~4557 tokens) to archive/session-0029.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0029.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-04T11:51 -->
## 2026-12-04T11:51 — doc_extract 0.2.0: PDF e foto pagina per pagina con il motore OCR del chiamante, fascicolo ne è l'adattatore; vert-20261127 = edaa952, master locale c807d22 con src/modules

Obiettivo: nel tempo morto dell'addestramento LoRA, migliorare i moduli (rfc/061) e integrarli in locale e nel git principale.
Fatto in .claude/worktrees/modules (ramo modules-20261204 su vert-20261127 f257baa):
- doc_extract 0.2.0: nuovo `pages` (read_pdf, ocr_pdf, read_image, OcrPage, Page, Pages, Engine = bytes → OcrPage con stati read/uncertain/empty/failed),
  un lock PDFium per processo, scadenza che lascia le pagine in Pages.left, nota per pagine scansionate senza motore.
  Extra `pdf` (pypdfium2 5.14.0, pillow 12.3.0, i pin del lock del server), chiavi locale pdf_*/ocr_*/image_*,
  formats.read(..., ocr=engine) per pdf e immagini, samples.pdf (PDF valido costruito in codice, anche cifrato), 16 test nuovi
  con una ricetta inglese come secondo dominio, README con l'esempio di page_ocr come motore senza importarlo.
- Server: fascicolo._pdf/_image/_ocr_pages passano da doc_extract.pages (alias doc_pages, perché `pages` è un nome locale
  ovunque in fascicolo); _worker adatta ocr.read_page, _quality rifà le righe di copertura con le stesse chiavi;
  tolti _read_scans, OCR_MAX_PAGES (morto), ocr_scale, il corpo di _clean; OcrResult.quality → outcome();
  formats.LOCALE sovrascrive ocr_pending con OCR_PENDING + riesamina_allegato, usato anche da _write_ocr;
  modules.txt doc_extract[ole,heic,pdf]; AREA.md di server e moduli aggiornati.
Verifica: `python check.py --host trainer` → prima corsa rossa (chiave pdf_damaged non vista dal test del catalogo,
zero-width space crudo da un heredoc, noqa inutili, import non ordinato), seconda exit 0: agent_providers 14,
bounded_planner 9, page_ocr 11, doc_extract 166, server 1763 passati 1 saltato, ruff ok, gen_dart current, tripwire 0.
Host pulito dopo (nessuna /tmp/daylex-check-*, nessun processo; train, queue26, queue27, api, ocr attivi; 81 GB).
Integrazione: commit edaa952; vert-20261127 avanzato con CAS f257baa→edaa952 (daylex-11 avvisato; il suo worktree è
detached). Master locale: c807d22 = 751e3fa + src/modules + practices/reusable-modules.md, da indice temporaneo, CAS,
poi `git reset` dei percorsi; nessun push. Checkout principale: src/modules scritto da master, ma bounded_planner
riportato alla 0.1.0 (a7837b2) perché il server lì (5ad0f90) importa bounded_planner.providers/personal.
Negato dal classificatore: `git restore --source=edaa952 --worktree -- src/server check.py` nel checkout principale
(prima verificato: ogni file da sovrascrivere o togliere è identico a 5ad0f90, a7837b2 o 751e3fa). Non aggirato.
Worktree modules rimosso; il ramo modules-20261204 resta (branch -d confronta con master).
Aperto: allineamento del checkout principale (server, check.py, patch client embedded_browser) su OK dell'utente;
limiti di guard dal chiamante; _write_ocr indicizza solo le pagine "read" (una "uncertain" letta in sottofondo perde
il testo, preesistente, non toccato).

<!-- sinapsi:entry 2026-12-04T13:13 -->
## 2026-12-04T13:13 — doc_extract 0.3.0: limiti dal chiamante (Limits per chiamata e thread) e pagina OCR letta in parte che conserva il testo in sottofondo e nel riesame; vert-20261127 = fbda2f3, master locale f1d7032

Obiettivo: chiudere i due difetti aperti dalla patch precedente ("risolvi allora questi bug").
1. Pagina OCR "uncertain" (fascicolo.py, preesistente): _write_ocr indicizzava solo le pagine "read"; una pagina
   letta in parte in sottofondo perdeva il testo e restava fuori da _ocr_left, e il riesame la scartava.
   Ora _OCR_TEXT = {read: 2, uncertain: 1} e _replaces(new, held): una lettura sostituisce la pagina se dà un testo
   almeno intero quanto quello che la pagina ha; una letta per intero non è sostituita da una parziale.
   reprocess_tool conta come riuscite read e uncertain.
   Test nuovi in test_large_files.py (_ocr_answers): sottofondo che legge in parte (testo conservato, non ripresa,
   copertura incompleta) e riesame in tre passi (uncertain→uncertain, →read, read resta read).
2. Limiti di doc_extract (0.2.0 → 0.3.0): le costanti guard.MAX_* diventano Limits (dataclass immutabile, stessi
   valori), LIMITS predefinito; read/sniff accettano limits= e lo tengono per la chiamata nel suo thread
   (ContextVar, guard.within); guard.limits() per chi legge; Archive cattura i limiti all'apertura (Archive.xml).
   office, mail, markup, rtf, signed, libreoffice, docx leggono guard.limits(). Test: helper con limits=, nessun
   monkeypatch di guard.MAX_*, nuovo test che i limiti valgono per la chiamata e per nessun altro thread.
   README: paragrafo dei limiti e nota 0.3.0 (costanti tolte, stesso nome in minuscolo). pyproject 0.3.0.
Verifica: `python check.py --host trainer` verde (doc_extract 167, server 1765 passati, 1 saltato); con la
correzione di fascicolo tolta falliscono esattamente i 2 test nuovi, per le ragioni attese. Host pulito, training e
code intatti, 81 GB liberi.
Git: commit fbda2f3 su modules-20261204; vert-20261127 edaa952 → fbda2f3 con CAS; master c807d22 → f1d7032 (solo
src/modules/doc_extract, indice temporaneo, CAS), poi `git checkout master -- src/modules/doc_extract` nel
checkout principale. Nessun push. Worktree modules rimosso; .claude/worktrees/vert non toccato; daylex-11 avvisato.
rfc/061: Decision con 0.3.0 e master f1d7032, compressa sotto il target (3982 token).
Aperti: document_review apre il PDF da sé; nomi dei provider in un solo posto; allineamento del checkout
principale in attesa dell'utente.

<!-- sinapsi:entry 2026-12-05T13:26 -->
## 2026-12-05T13:26 — queue26 e queue27: sui 256 casi di test il 9B verticalizzato sul server snello fa 251 contro i 60 della produzione (+206 −3 con i run_evals); Inkling 219, Qwen 27B 236, nuovo LoRA da due insegnanti 240, tutti peggiori del 9B; sui run_evals Inkling è avanti (57 contro 48 su due corse, indizio)

Obiettivo: misurare quale architettura dà il salto rispetto all'agente dell'app. Con l'OK dell'utente del 03-12, durante la manutenzione daylex-llm si ferma per le prove senza chiedere.
Modifiche, tutte in .scratch e installate sull'host con .new e mv:
- worker.py registra la classe dell'eccezione.
- bench.py ha --grader (le eval di src32 contro un'API con un altro codice) e traced() tollerante.
- queue_lib.sh ha use_source, il passaggio esplicito di LEAN_HARNESS e LLAMA_BIN e la guardia `unreported`: con 3 run reportDelivered 0 la variante va da parte e la coda si ferma.
- queue26.sh misura produzione, Inkling, 27B e il nuovo LoRA sul dev; queue27.sh misura gli stessi sul test.
- $V/srcprod è la copia di /opt/daylex/api/daylex_server; l'impronta 5d72f152bf6e è verificata.
Risultati su test e dev, con McNemar esatto (teachers/compare26.txt, compare27.txt):
- Produzione 60 e 52, run_evals 12 e 12.
- v-9b-lean32 251 e 244, run_evals 24 e 24; contro la produzione sul test +206 −3.
- Inkling 219 e 247, run_evals 28 e 29; peggiore sul test (+3 −35), con 27 errori su 32 in appunto_nuovo (appunto scritto in un paragrafo nuovo).
- Qwen 27B 236 e 252, run_evals 27 e 25; peggiore sul test (+4 −19, p=0,003).
- lora-u32 (4172 esempi da Inkling e dal 27B, 1 epoca, val_loss 0,308) 240 e 234; peggiore (p=0,02). Dati ed epoche sono cambiati insieme.
- run_evals delle due corse sommate: Inkling 57/60 contro 48 (+12 −3, p=0,035, scenari ripetuti: solo un indizio).
Incidente: il 04-12 alle 06:46 unattended-upgrade e needrestart hanno riavviato la coda e il training (persi 5,9 h). Con l'OK dell'utente ho aggiunto /etc/needrestart/conf.d/daylex-vert.conf (^daylex-vert- non si riavvia), verificato con perl e con needrestart -r l.
Verifica: queue26.out e queue27.out sull'host, pairs.py, conteggio di reportDelivered (0 run perse). L'esito della produzione è controllato sulle chiamate: il documento arriva, l'editor conferma, l'agente crea documenti nuovi o manda alla scheda privata invece di modificare.
Il dossier README (worktree vert, non committato) ha la nuova sezione «Il confronto con la produzione».
Aperti:
- la scelta di cosa rilasciare (decide l'utente);
- altri scenari realistici per il 9B fuori distribuzione;
- separare dati ed epoche del LoRA;
- riavvio dell'host per il kernel 7.0.0-44 in attesa.

<!-- sinapsi:entry 2026-12-07T12:11 -->
## 2026-12-07T12:11 — Riordino LTS: archivio dei modelli verticalizzati sul trainer, RFC 001-063 archiviate in rfc/064 unica viva, un solo ramo master (vert-20261127 unito), host ripulito

Obiettivo (utente 07-12): prima di mettere online il 9B verticalizzato, una zona dove conservare ogni modello verticalizzato già fatto; poi uno stato LTS pulito, senza RFC obsolete o da chiudere né branch o worktree secondari.
Archivio dei modelli: /srv/daylex/models/vertical sul trainer (fuori dagli esperimenti; 0444 root; SHA256SUMS di 76 file, `sudo sha256sum -c --quiet SHA256SUMS` senza errori).
- qwen3.5-9b-daylex-v1 (lora-9b, il candidato), qwen3.5-9b-daylex-u32, gemma-4-12b-daylex-v1, qwen3.8-27b-daylex-mixed (spostato da q8-20261104).
- datasets/ con i due SFT; recipe/ con lora.sh, trainx.py, mine.py, i template e la versione di llama.cpp.
- Il catalogo è src/reports/docs/modelli-verticalizzati/README.md (copia sull'host come README.md).
RFC: tre agenti hanno esaminato 001-063 sul codice. Nessuna era aperta tranne 061, 062 e 063, che restano solo da rilasciare.
- archive_doc: archive/rfc-0008 (001-024), rfc-0009 (025-047), rfc-0010 (048-063), con il verdetto e le prove di ciascuna.
- rfc/064 (new_doc) è l'unica viva: il piano di rilascio del 9B snello con misure, prerequisiti e pulizie dopo il rilascio.
- Le ADR non sono state toccate: archive_doc accetta solo quelle già superate.
Git, commit sul ramo vert, unito a master:
- 34c81bb: provenance, la versione src32 misurata.
- 4558b71: schermata di manutenzione del client, da daylex-client 4753719.
- 5797d72: maintenance.sh message, che cambia il testo e tiene le esenzioni; sostituisce .scratch/maint_message.sh.
- f066d64: i report (catalogo dei modelli, dossier 02-12, diagnostica del 24-11, README di paper_agent).
- a3ec53c: i file di radice dell'utente (README, AGENTS.md con la frase su src/modules, practice, impostazioni degli agenti).
- 70a13ca: merge di master, senza modifiche ai file.
Verifica: `python check.py --host trainer` su 70a13ca, exit 0. Server 1769 passati e 1 saltato; doc_extract 167; agent_providers e bounded_planner OK; ruff OK; gen_dart aggiornato; tripwire 0. Flutter non gira sull'host.
Archivi, cancellazioni e host:
- Tag archive/: main-checkout-20261207 (istantanea completa del checkout principale, 351 file), main-worktree-20261127 (era refs/backup), browser-20261121, daylex-20261121, security-client-20261120 (rami non uniti).
- Cancellati gli altri 9 rami secondari, tutti già contenuti; potati i 2 worktree morti in Temp.
- Host: .scratch in $V/scratch-20261207.tgz (sha verificato). src5, src7, src23-31 e le sonde in $V/old-sources-20261207.tgz (5088 voci) e poi rimossi.
- Host: /dev/shm svuotato (~17 GB di ambienti OCR del 27-11, nessun processo li usava); reset-failed di 35 unità transitorie fallite.
Ancora aperto: il rilascio (rfc/064) e l'OK dell'utente.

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
