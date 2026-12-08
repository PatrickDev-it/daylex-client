# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (138 lines, ~4462 tokens) to archive/session-0030.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0030.md is the LATEST and the only one usually worth opening. -->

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

<!-- sinapsi:entry 2026-12-07T17:32 -->
## 2026-12-07T17:32 — Pulizia del disco del trainer: 76 → 231 GB liberi togliendo modelli scaricati, basi HF, ambienti di addestramento, ISO e cache; manifest con impronte in src/reports/docs/pulizia-disco-2026-12-07

Obiettivo: liberare spazio di lavoro sul trainer (76 GB liberi contro una soglia di ~69). L'utente ha chiesto il piano
aggressivo: togliere tutto ciò che si riscarica o si rigenera e tenere ciò che è costato addestramento o calcolo. Ha
dato il consenso esplicito dopo che il classificatore dei permessi aveva bloccato la prima cancellazione.
Prima di cancellare:
- servizi attivi e file aperti: solo il 9B di produzione è in uso;
- revisioni HF lette dai metadati;
- VM: il disco Linux non ha un'immagine base, la ISO Windows serve solo con il file `install`;
- SHA-256 di 26 file ed elenco dei pacchetti dei due ambienti di addestramento.
Tranche 1, 76 → 97 GB: cache uv, pip, torch, HF voce, .nv, .triton e triton di train; pip e pub di daylex; avanzi
/var/tmp/daylex-* del 24-25-11; build dell'app prima di b3201; apt clean.
Tranche 2, 97 → 231 GB:
- Qwen 27B IQ3, gemma-4-E2B, gemma-3-270m, candidates (Inkling Q8 e IQ3, Gemma 26B, Gemma 12B), vert2 Spark;
- train/hf (Qwen3.5-9B, Spark, gemma-12B nf4), train/venv e train/python, vert-20261127/trainenv;
- tts/models Qwen3-TTS, ISO delle VM;
- rotazione del journal (478 MB).
Tenuti: vertical, tts/runs, scratch e datasets, dischi delle VM, risultati degli esperimenti (backup paperagent e
retrieval), llama-new, ocr/prodenv, pesi OCR, il 9B di produzione, le cache HF e i dati dell'app di daylex.
Verifica:
- df: 231 GB liberi, 47% usato;
- daylex-api e daylex-llm attivi, /health ok;
- check.py --host trainer: exit 0 (moduli 202, server 1781 + 1 saltato, tripwire 0).
Manifest nel repo: README con fonte e revisione di ogni voce, sha256.txt, train-venv.freeze.txt, trainenv.freeze.txt.
Il catalogo dei modelli verticalizzati ora rimanda al manifest per le basi HF.

<!-- sinapsi:entry 2026-12-07T19:56 -->
## 2026-12-07T19:56 — Passo 4: banco OCR duro (fax, storte, timbri, foto di sbieco, pieghe, sbiadite) e confronto dei motori; MiniCPM-OCR resta, nessun controllo incrociato

Obiettivo: il passo 4 del piano, cioè un banco OCR più difficile e il confronto di MiniCPM-OCR con PaddleOCR-VL 1.6 e TeleOCR.
- evals.fidelity:
  - `make --hard --first SEED` crea 7 varianti dure: fax204, faxcopy, skew, stamp, keystone, curl, faded;
  - `read --engine minicpm|paddle-vl|http --into CARTELLA`; `score --into`;
  - `compare` affianca le cartelle e calcola McNemar esatto contro la prima.
- Test: 8 nuovi in test_fidelity_bench (compare e un test per ogni variante dura).
- Banco duro hard1: 147 pagine, 4263 token chiave, semi 10-12 mai usati per tarare.
- Motori, sul trainer in $F/engines con fonti e impronte nel resoconto:
  - PaddleOCR-VL 1.6 con la sua pipeline (paddlex 3.7.2, vlenv) e il GGUF ufficiale su llama-server;
  - TeleOCR con la sua pipeline su vLLM 0.11 (teleenv, Python 3.12), servito da teleocr_page.py, in Detection e in Segmentation.
- Risultati sul banco duro, token esatti:
  - MiniCPM 97,98% (GPU 97,94, uguale: p=0,62);
  - PaddleOCR-VL 94,70%;
  - TeleOCR 92,40%, con segmentazione 94,96%;
  - McNemar per MiniCPM: 165-25, 274-36, 165-36 (p da 1e-21 a 1e-46).
- Banco quotidiano set4: MiniCPM 99,88%, PaddleOCR-VL 96,72%, TeleOCR 99,66%.
- PaddleOCR-VL scarta note e intestazioni. TeleOCR in Detection non raddrizza le pagine storte né le foto.
- crosscheck.py prova un secondo motore come controllo: sul banco duro prende 17-20 dei 42 errori silenziosi, ma segna 31-60 pagine, quasi tutte giuste. Non conviene.
- Decisione: MiniCPM resta, nessun cambio di motore. Resoconto in src/reports/docs/ocr-motori-2026-12-07/.
- Verifica: `python check.py --host trainer` exit 0 (moduli 202; server 1782 passati e 8 saltati: le varianti dure senza Pillow nell'ambiente di check, eseguite nel prodenv: 17/17).
- Commit 6996901. lessons: due voci nuove e la sezione del 07-12 separata.
- Errori residui di MiniCPM: cifre scambiate nel faxcopy, "gemaio", "Sez. III" letto "Sez. II", matricole con O fra le cifre.

<!-- sinapsi:entry 2026-12-07T22:07 -->
## 2026-12-07T22:07 — Use a frozen pnpm lock for web tooling

- The client web tooling installs through the shared pnpm store.
- The old npm lock and new pnpm lock agree on all 14 registry versions and checksums.
- The frozen install and all 11 Node tests passed in staging on C:.
- The old lock is archived on C:. No app source or deployment settings changed.

<!-- sinapsi:entry 2026-12-07T22:34 -->
## 2026-12-07T22:34 — Install the Daylex API with uv

- Use uv for the Windows development environment and the Linux installer.
- The Linux dependency pins and hashes are preserved.
- The Windows suite passed 1757 tests and skipped 40. The installer passed Bash syntax checking.
- The Linux pinned requirements resolved with hash checking in a uv dry run.
- The dev lock covers the document readers and Windows timezone data. Evaluation snapshots use LF on both systems.

<!-- sinapsi:entry 2026-12-08T10:22 -->
## 2026-12-08T10:22 — page_ocr 0.4.0: una regione tagliata dal server rende la pagina incerta; rfc/067-070 sui livelli OCR; slot 12288 respinto, 3 strisce leggono le tabelle dense

Obiettivo: dopo il passo 4, l'ordine dei livelli di un OCR e se confrontare 2-3 letture; test e harness al limite
(pagine estreme, file da 10.000 pagine) per MiniCPM-OCR; poi, su richiesta dell'utente, una RFC per ognuno dei quattro
punti aperti e subito il fix del primo (troncamento silenzioso).
Commit del 07-12 sera: 38bb91b doc_extract 0.6.0 (ogni pagina di un TIFF multipagina, prima si leggeva la prima);
df87233 evals.fidelity (`--extreme`, `long make/read/score`: un fascicolo da 10.000 pagine letto da Store.add_file e
continue_ocr); 31ceb6f page_ocr 0.3.0 (layout_provider esplicito: l'SDK 1.0.6 ha V4 come default).
Misure del 07-12 (rfc/067): TTS Jev best-of-4 non paga (chiavi 6 contro 4, 21 contro 12, 4,7x calcolo); V4 + deform
+0,59 punti su extreme1 (p 0,00035) ma +7 silenziosi su hard1 (rfc/070); file lungo: testo incorporato 100%, scansioni
come lette da sole, 0/34 bianche con testo, note ferme in sottofondo (rfc/069).
RFC nuove (new_doc): rfc/067 livelli L0-L7 e infrastruttura finale di page_ocr; rfc/068 tagli; rfc/069 note; rfc/070 V4.
Fix (6cd895e, page_ocr 0.4.0): `_Counted` avvolge l'engine per pagina e conta `finish_reason == "length"` in
`Page.cut`; il worker dà `cut_regions`, `OcrResult.outcome()` rende uncertain ogni ragione di `WORDS_MISSING`.
Trovato dal probe: 0.3.0 aveva messo layout_provider sesto e il worker (Settings per posizione) non partiva più;
campo rimesso in coda, il worker passa per nome, il finto Settings del test server accetta solo nomi.
Misure dell'08-12 su GPU, tabelle su una sola pagina (probe_e; le probe_d andavano su due pagine PDF):
slot 8192 → le 4 tabelle tagliate ora uncertain; slot 12288 → 60x10 594/600 ma 3 tabelle illeggibili (≤142/740)
dette read: respinto. Strisce (probe_f) a slot 8192: 3 bande 2597/2600 chiavi sulle tagliate contro 1220, 25-27 s per
pagina contro 14-17; 2 bande perdono 210 chiavi della 70x8 in silenzio. Su CPU una tabella densa supera i 180 s
(engine_error). L5 non vede «513,532,59» (GROUPED_FIGURE solo coi punti).
Verifica: `python check.py --host trainer` exit 0 (albero f590ce963cb8): page_ocr 16, doc_extract 209, server 1785
passati e 19 saltati, ruff, gen_dart, tripwire 0.
Aperto: rfc/068 §3 sulle tabelle reali e su CPU, rfc/069, rfc/070, il resoconto in src/reports/docs/, il rilascio.
