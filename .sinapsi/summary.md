<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
practices/ … 7 files, none ranked
src/
  client/
    app/
      assets/fonts/
        Carlito-Bold.ttf                      2026-11-21
        Carlito-BoldItalic.ttf                2026-11-21
        Carlito-Regular.ttf                   2026-11-21
        EBGaramond-Bold.ttf                   2026-11-21
        EBGaramond-BoldItalic.ttf             2026-11-21
      lib/
        features/document/
          export/
            export_model.dart                 2026-12-07
          model/
            document.dart                     2026-11-21
            style.dart                        2026-12-07
        l10n/
          app_localizations.dart              2026-12-07
          app_localizations_en.dart           2026-12-07
          app_localizations_it.dart           2026-12-07
    site/fonts/
      Archivo.ttf                             2026-11-19
  modules/
    doc_extract/
      doc_extract/
        identifiers.py                        2026-12-07
      tests/
        test_figures.py                       2026-12-07
      README.md                               2026-12-07
      pyproject.toml                          2026-12-07
    page_ocr/
      README.md                               2026-12-07
  server/
    daylex_server/casefile/
      fascicolo.py                            2026-12-07
    evals/
      fidelity.py                             2026-12-07  edited this session
    tests/
      test_fidelity_bench.py                  2026-12-07  edited this session
README.md                                     2026-12-07
… 4 more, none ranked
# 21 of 894 files are on this map — the rest are unranked, not hidden.
```
<!-- sinapsi:end -->

!-- sinapsi:end -->

- 2026-11-04T14:07 — Benchmark paritario operativo: 960 prove, 864 richieste API e baseline RAG; evidenze contestualizzate rilasciate
- 2026-11-04T13:26 — Chiarita la sequenza post-Fase0: baseline e verificatori prima di fonti, RAG, strumenti e training
- 2026-11-04T13:17 — Priorità API Fase0 rilasciate: 549 test, 20 regressioni corrette, cache tokenizer 25→1 RPC e rollout verificato
- 2026-11-04T12:44 — Audit integrale backend Qwen/RAG: 100 file, nove controesempi e priorità RFC025 riviste
- 2026-11-04T12:16 — Analisi e RFC025 per Qwen27B legale: RAG multivigente, fonti e dataset qualificati, SFT/DPO/RL e roadmap misurabile
- 2026-11-04T10:45 — Attivati controllo linguistico per revisione ed export PDF verificato: API 4b7971f2e76d, app b11 e ZIP Mac allineati; copertura italiana ancora parziale.
- 2026-11-03T10:00 — Ricognizione RFC aperte: grammatica RFC018 non implementata; output 27B e Gemma senza nuovo training
- 2026-11-02T21:20 — Fascicoli estesi: identità SHA, copertura e upload limitati in produzione b9; benchmark 102 file/2852 pagine

<!-- Older entries: archive/session-0007.md (the latest archive). -->

## Where things stand

Daylex ha un solo ramo, master, verde sul trainer. La produzione gira ancora il server di novembre, quindi ogni rilascio
del lavoro su master è il rilascio di rfc/064, che aspetta la scelta dell'utente. Il candidato è il 9B verticalizzato v1
sul server snello: 251 sul test contro 60 della produzione. La lettura dei documenti è misurata su due banchi: 99-100%
per variante su quello quotidiano, 97,98% su quello duro (fax, pagine storte, timbri, foto di sbieco). MiniCPM-OCR batte
PaddleOCR-VL 1.6 e TeleOCR su entrambi e resta il motore. Prossimi passi: la scelta del rilascio, nuovi controlli in
doc_extract per i residui OCR (mesi, totali delle tabelle) e i difetti della revisione critica.

## Recent sessions

- 2026-12-07T19:56 — Passo 4: banco OCR duro (fax, storte, timbri, foto di sbieco, pieghe, sbiadite) e confronto dei motori; MiniCPM-OCR resta, nessun controllo incrociato
- 2026-12-07T17:32 — Pulizia del disco del trainer: 76 → 231 GB liberi togliendo modelli scaricati, basi HF, ambienti di addestramento, ISO e cache; manifest con impronte in src/reports/docs/pulizia-disco-2026-12-07
- 2026-12-07T17:18 — Commit del banco di fedeltà; doc_extract 0.5.0 segnala i riferimenti normativi a un carattere da uno noto (silenziosi 3→1); i logprob dell'OCR non distinguono gli errori; deploy dei moduli bloccato: la produzione è il server di novembre
- 2026-12-07T16:45 — Fedeltà dell'estrazione documenti: banco sintetico di 4060 token chiave sul percorso di produzione, esatti dal 71,67% (ibrido) al 99,0-100% per variante, 0 mancanti; doc_extract 0.4.0 e page_ocr 0.2.0 non committati né in produzione
- 2026-12-07T13:20 — Revisione critica in sola lettura di moduli, harness, browser, ricerca e valutazioni contro i migliori progetti open source
- 2026-12-07T12:11 — Riordino LTS: archivio dei modelli verticalizzati sul trainer, RFC 001-063 archiviate in rfc/064 unica viva, un solo ramo master (vert-20261127 unito), host ripulito
- 2026-12-05T13:26 — queue26 e queue27: sui 256 casi di test il 9B verticalizzato sul server snello fa 251 contro i 60 della produzione (+206 −3 con i run_evals); Inkling 219, Qwen 27B 236, nuovo LoRA da due insegnanti 240, tutti peggiori del 9B; sui run_evals Inkling è avanti (57 contro 48 su due corse, indizio)
- 2026-12-04T13:13 — doc_extract 0.3.0: limiti dal chiamante (Limits per chiamata e thread) e pagina OCR letta in parte che conserva il testo in sottofondo e nel riesame; vert-20261127 = fbda2f3, master locale f1d7032
- 2026-12-04T11:51 — doc_extract 0.2.0: PDF e foto pagina per pagina con il motore OCR del chiamante, fascicolo ne è l'adattatore; vert-20261127 = edaa952, master locale c807d22 con src/modules
- 2026-12-03T18:43 — queue24 e queue25 lette: Gemma 26B-A4B 405/512 da solo e nessun aiuto come revisore del 9B (228 contro 232, p=0,50); dalle 06:56 UTC l'orchestratore cloud non compone più il resoconto e invalida il controllo 9B + 9B

<!-- Older entries: archive/session-0030.md (the latest archive). -->
