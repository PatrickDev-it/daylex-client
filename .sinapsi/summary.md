<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
modules/
  agent_providers/
    agent_providers/
      __init__.py                             2026-12-08  edited this session
    README.md                                 2026-12-08  edited this session
    pyproject.toml                            2026-12-08  edited this session
  bounded_planner/bounded_planner/
    __init__.py                               2026-12-08  edited this session
  doc_extract/
    doc_extract/
      samples.py                              2026-12-08  edited this session
    tests/
      test_package.py                         2026-12-08  edited this session
  page_ocr/ … 5 files, none ranked
  README.md                                   2026-12-08  edited this session
practices/
  reusable-modules.md                         2026-12-08  edited this session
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
    evals/
      fidelity.py                             2026-12-08
    tests/
      test_cloud_planning.py                  2026-12-08
      test_layers.py                          2026-12-08  edited this session
… 5 more, none ranked
# 19 of 783 files are on this map — the rest are unranked, not hidden.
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

- master a 891cc1e, verde sul trainer (server 1809 passati, moduli 220). I moduli Python sono in modules/ alla
  root, fuori dal prodotto (rfc/075); AGENTS.md aggiornato ma da committare dall'utente.
- A6 e A3 committati. Configurazione approvata: 9B daylex-v1 sul server snello, pianificatore cloud, MiniCPM-OCR
  con layout V4, OCR in GPU accanto al 9B (rfc/074, misure in attesa della GPU occupata dai job chatstory).
- Produzione SOSPESA; in produzione c'è il server di novembre. Rilascio (rfc/064) solo con OK.
- Aperti: embedded_browser fuori da src/client, uv.lock contro requirements.lock (12 pin), correzioni A1-A5 e M1-M6,
  grafo Sinapsi vivo da rigenerare.

## Recent sessions

- 2026-12-08T14:50 — Moduli fuori dal prodotto: src/modules → modules/ alla root come in chatstory_studio (rfc/075, 891cc1e), deploy e check.py con una relazione sola
- 2026-12-08T14:39 — MCP sinapsi riaggiunto (.mcp.json da HEAD); il grafo vivo non si rigenera: build rifiutato per lo stato del grafo, non per il runtime
- 2026-12-08T14:18 — sinapsi.json ignore: binari, lock, Xcode/Flutter generati e localizzazioni ARB fuori dal grafo (19240 → 16740 nodi, 64 → 0 binari letti)
- 2026-12-08T14:04 — A6 e A3 corretti e committati (072624c, f49c464, d30b36b); deroga V4 approvata; rfc/074 OCR in GPU accanto al 9B proposta, misure in attesa della GPU
- 2026-12-08T13:05 — uv e pnpm committati così come sono (11b57dc) e verificati sulla cache condivisa e sul trainer; check.py installa con uv (ce6cd61); corretto un test TIFF instabile (1302fd1)
- 2026-12-08T12:30 — Punti 1-4 chiusi: page_ocr 0.5.0 (V4 + deform, 1083e6b), strisce respinte su tabelle reali e CPU, CPU rimisurata a 8 thread, resoconto ocr-livelli (b5c92a1); produzione sospesa fino al rilascio
- 2026-12-08T10:22 — page_ocr 0.4.0: una regione tagliata dal server rende la pagina incerta; rfc/067-070 sui livelli OCR; slot 12288 respinto, 3 strisce leggono le tabelle dense
- 2026-12-07T22:34 — Install the Daylex API with uv
- 2026-12-07T22:07 — Use a frozen pnpm lock for web tooling
- 2026-12-07T19:56 — Passo 4: banco OCR duro (fax, storte, timbri, foto di sbieco, pieghe, sbiadite) e confronto dei motori; MiniCPM-OCR resta, nessun controllo incrociato

<!-- Older entries: archive/session-0032.md (the latest archive). -->
