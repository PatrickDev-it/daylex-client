<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
modules/ … 2 files, none ranked
practices/
  reusable-modules.md                         2026-12-08
  … 6 more, none ranked
src/
  client/app/lib/features/document/
    export/
      export_model.dart                       2026-12-07
    model/
      document.dart                           2026-11-21
      style.dart                              2026-12-07
  server/
    contract/tool_cases.json                  2026-12-07
    daylex_server/
      agent/
        checks.py                             2026-12-08
        runs.py                               2026-12-08
      casefile/
        fascicolo.py                          2026-12-08
      docsim.py                               2026-12-07
    deploy/
      daylex-api.service.d/
        80-admin.conf                         2026-12-09  edited this session
        95-owner-planner.conf                 2026-12-09  edited this session
      common.env                              2026-12-09
    evals/
      fidelity.py                             2026-12-08
    scripts/
      release_check.py                        2026-12-09  edited this session
    tests/
      test_cloud_planning.py                  2026-12-08
      test_config.py                          2026-12-09
      test_release_check.py                   2026-12-09  edited this session
    AREA.md                                   2026-12-08
README.md                                     2026-12-08
… 4 more, none ranked
# 19 of 750 files are on this map — the rest are unranked, not hidden.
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

- Daylex master a 379ea74, verde sul trainer.
- PRODUZIONE RILASCIATA il 09-12 (rfc/064 ACCEPTED):
  - 9B + LoRA a 4 × 65536, OCR sulla GPU;
  - libreria legale e indice 41df681d (scadono l'08-01-2027);
  - pianificatore Opus con l'abbonamento del titolare per ogni account di prova.
- La manutenzione resta attiva con le esenzioni: aprire agli altri richiede un OK a parte.
- Ritorno con gli snapshot novembre e dicembre-rilascio.
- Il release check ora vede anche le unità e i drop-in che differiscono da deploy/.
- Prossimo:
  - le leve di rfc/064 Consequences;
  - un solo produttore della libreria;
  - la RFC dell'orchestratore Opus.

## Recent sessions

- 2026-12-09T12:32 — rfc/064 rilasciata: sospensione tolta, Daylex acceso con libreria e indice 41df681d, sorgente a HEAD, snapshot dicembre-rilascio; release check ora confronta unità e drop-in con deploy/ (379ea74)
- 2026-12-09T12:07 — rfc/064 punto 3: libreria legale di dicembre 41df681d dalla pipeline, misurata pari a novembre e installata dietro la sospensione; decisioni dell'utente e regola di AGENTS.md (e202574, bb1c0bd, f0db673)
- 2026-12-09T10:45 — rfc/064 punto 4: la configurazione 4 × 65536 installata, misurata e provata nel ritorno a novembre; sei difetti di deploy corretti; il rilascio aspetta la libreria legale (10dcd0e, cc2cd32, 19285fe)
- 2026-12-09T02:06 — rfc/064 §1: il contesto utile del 9B per un utente è 64k token; KV q4_0 gratuita fino a 64k, LoRA peggiore oltre 8k, il ragionamento giusto 44/46 quando finisce (9105f4d)
- 2026-12-08T21:12 — rfc/074 misurato: l'OCR su GPU accanto al 9B sta in memoria e legge 53 file/min con il layout su GPU, ma il cancello di contesa non passa; decisione aperta (40b8152)
- 2026-12-08T17:27 — Valutazione di prontezza per il rilascio del 9B con MiniCPM-OCR: codice pronto, mancano misure (rfc/064 §1, rfc/074) e prerequisiti non di codice
- 2026-12-08T17:20 — I quattro moduli spostati sullo shelf condiviso D:\@modules (rfc/112): link e lock in Daylex, export per il trainer e il rebuild, push su GitHub
- 2026-12-08T16:59 — I 33 RFC della revisione dei moduli implementati in parallelo, verificati due volte sul trainer, portati su master e archiviati (rfc/079-111)
- 2026-12-08T15:42 — Revisione riga per riga dei quattro moduli: 33 RFC proposti (rfc/079-111), nessun codice cambiato
- 2026-12-08T15:22 — Handoff ripristinato: la chiusura precedente aveva registrato il riferimento al file invece del testo

<!-- Older entries: archive/session-0034.md (the latest archive). -->
