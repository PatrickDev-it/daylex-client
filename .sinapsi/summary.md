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
      api.env                                 2026-12-09
      daylex-ocr.service                      2026-12-09
      install.sh                              2026-12-09
    evals/
      fidelity.py                             2026-12-08
    scripts/
      release_check.py                        2026-12-09
    tests/
      test_cloud_planning.py                  2026-12-08
      test_config.py                          2026-12-09
      test_release_check.py                   2026-12-09
    AREA.md                                   2026-12-08
README.md                                     2026-12-08
… 4 more, none ranked
# 19 of 748 files are on this map — the rest are unranked, not hidden.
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

- Daylex master a 19285fe, verde sul trainer (server 1876, doc_extract 392). Nessun push di Daylex.
- Moduli sullo shelf `D:\@modules` (rfc/112): agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1, doc_extract 0.11.1.
- La release di dicembre è installata sul trainer dietro la sospensione:
  - 9B + LoRA, build 15fcfc7, 4 × 65536 q4_0, server snello;
  - OCR e layout sulla GPU (rfc/074 B), worker a 4 GB.
- Esiti:
  - run_evals 24 e 22 contro 24 del candidato, nessuna perdita dal 64k;
  - VRAM massima 13,43 GB su 16,3;
  - ritorno a novembre provato nei due sensi (`snapshot.sh`).
- Bloccante: la libreria legale. Quella di novembre ha 34 giorni, oltre i 30 ammessi; quella che `-FreshLegal` ricostruisce ha 16 atti in meno (GDPR, AI Act, TUIR…) e niente ricerca dense. Strada raccomandata: una nuova generazione dalla pipeline di rfc/035.
- Prossimo: punto 3, le decisioni dell'utente:
  - libreria;
  - credenziale del pianificatore;
  - informativa;
  - schema dei metadati;
  - voce.
- Produzione SOSPESA, manutenzione con le sue esenzioni. Rilascio solo con OK.

## Recent sessions

- 2026-12-09T10:45 — rfc/064 punto 4: la configurazione 4 × 65536 installata, misurata e provata nel ritorno a novembre; sei difetti di deploy corretti; il rilascio aspetta la libreria legale (10dcd0e, cc2cd32, 19285fe)
- 2026-12-09T02:06 — rfc/064 §1: il contesto utile del 9B per un utente è 64k token; KV q4_0 gratuita fino a 64k, LoRA peggiore oltre 8k, il ragionamento giusto 44/46 quando finisce (9105f4d)
- 2026-12-08T21:12 — rfc/074 misurato: l'OCR su GPU accanto al 9B sta in memoria e legge 53 file/min con il layout su GPU, ma il cancello di contesa non passa; decisione aperta (40b8152)
- 2026-12-08T17:27 — Valutazione di prontezza per il rilascio del 9B con MiniCPM-OCR: codice pronto, mancano misure (rfc/064 §1, rfc/074) e prerequisiti non di codice
- 2026-12-08T17:20 — I quattro moduli spostati sullo shelf condiviso D:\@modules (rfc/112): link e lock in Daylex, export per il trainer e il rebuild, push su GitHub
- 2026-12-08T16:59 — I 33 RFC della revisione dei moduli implementati in parallelo, verificati due volte sul trainer, portati su master e archiviati (rfc/079-111)
- 2026-12-08T15:42 — Revisione riga per riga dei quattro moduli: 33 RFC proposti (rfc/079-111), nessun codice cambiato
- 2026-12-08T15:22 — Handoff ripristinato: la chiusura precedente aveva registrato il riferimento al file invece del testo
- 2026-12-08T15:20 — I quattro punti ispirati a Music: una risoluzione sola (rfc/076), composizione dell'host e release check (rfc/077), superficie dichiarata dei moduli (rfc/078)
- 2026-12-08T14:50 — Moduli fuori dal prodotto: src/modules → modules/ alla root come in chatstory_studio (rfc/075, 891cc1e), deploy e check.py con una relazione sola

<!-- Older entries: archive/session-0033.md (the latest archive). -->
