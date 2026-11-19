<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
.github/ … 1 file, none ranked
diagnostics/ … 4 files, none ranked
docs/ … 3 files, none ranked
download_site/
  OPERATIONS.txt                              2026-11-07
  … 12 more, none ranked
paper_agent_server/
  contract/tool_cases.json                    2026-11-12
  deploy/
    LEGAL-SOURCES.md                          2026-11-18
    api.env                                   2026-11-18
    retrieval-requirements.txt                2026-11-12
  evals/
    cases.py                                  2026-11-12
    table_fill_e2e.py                         2026-11-18
  paperagent_server/
    admission.py                              2026-11-18
    analysis.py                               2026-11-18
    app.py                                    2026-11-18
    checks.py                                 2026-11-18
    fascicolo.py                              2026-11-18
    playbooks.py                              2026-11-12
    provenance.py                             2026-11-18
    runs.py                                   2026-11-18
    runstate.py                               2026-11-18
  scripts/ … 8 files, none ranked
  tests/ … 74 files, none ranked
  … 1 more, none ranked
practices/ … 6 files, none ranked
.gitignore                                    2026-11-19
sinapsi.json                                  2026-11-19
# 18 of 307 files are on this map — the rest are unranked, not hidden.
```
<!-- sinapsi:end -->

!-- sinapsi:end -->

- 2026-11-04T14:07 — Benchmark paritario operativo: 960 prove, 864 richieste API e baseline RAG; evidenze contestualizzate rilasciate
- 2026-11-04T13:26 — Chiarita la sequenza post-Fase0: baseline e verificatori prima di fonti, RAG, strumenti e training
- 2026-11-04T13:17 — Priorità API Fase0 rilasciate: 549 test, 20 regressioni corrette, cache tokenizer 25→1 RPC e rollout verificato
- 2026-11-04T12:44 — Audit integrale backend Qwen/RAG: 100 file, nove controesempi e priorità RFC025 riviste
- 2026-11-04T12:16 — Analisi e RFC025 per Qwen27B sui flussi documentali: RAG multivigente, fonti e dataset qualificati, SFT/DPO/RL e roadmap misurabile
- 2026-11-04T10:45 — Attivati controllo linguistico per revisione ed export PDF verificato: API 4b7971f2e76d, app b11 e ZIP Mac allineati; copertura italiana ancora parziale.
- 2026-11-03T10:00 — Ricognizione RFC aperte: grammatica RFC018 non implementata; output 27B e Gemma senza nuovo training
- 2026-11-02T21:20 — Fascicoli estesi: identità SHA, copertura e upload limitati in produzione b9; benchmark 102 file/2852 pagine

<!-- Older entries: archive/session-0007.md (the latest archive). -->

## Where things stand

Production API 5b992f8b693b (perf-r 7587fc4) is live and out of maintenance since 18-11 09:24 UTC: R + rfc/046 switches B1 C1 C2 C3 D2 + rfc/047 table fill; B2 off.
LLM unchanged: Qwen3.8-27B UD-IQ3_XXS on llama.cpp 7fe450e. The OK'd Qwen4-27B swap waits for official weights plus an unsloth/bartowski GGUF that passes the eval.
Root master 768e429 = production byte for byte; eval instance 8797 serves the same package.
Sinapsi's graph now indexes only live code (rfc/038 step 2, 19-11): 4247 nodes, no shadow copies, server structure unchanged.
Next: watch preview runs with s1811_watch.py (counts only), measure B1 alone if work-turn first text or conv duration grows, re-measure 7bd5b8d with a step_limit cure.
App b2001 live; client CI on the Ubuntu server; push and app release need the user's OK.

## Recent sessions

- 2026-11-19T01:20 — sinapsi.json ignore: graph keeps only live code (8105 -> 4247 nodes, server nodes and SCIP edges identical, ambiguous server symbols 156 -> 8); rfc/038 step 2 done
- 2026-11-18T09:38 — Qwen4-27B swap requested: its weights are not released (Qwen org newest LLM = Qwen3.8; third-party "Qwen4-27B" GGUF repos empty or mislabeled), nothing installed, production unchanged
- 2026-11-18T09:25 — 18-11: rfc/046 switches (05:16) and rfc/047 table fill 5b992f8b693b (09:06) released after six morning measurements; master 768e429 = production; maintenance lifted 09:24 UTC
- 2026-11-18T01:57 — Maintenance moved to 09:30 UTC; rfc/047 morning measurement chain, release script (dry-run passed) and analysis staged on the host, under the user's full-autonomy release mandate
- 2026-11-18T01:25 — rfc/047 table fill implemented on branch table-fill-20261118 (8d6095b, TABLE_FILL off) with its night measurement script; nothing released
- 2026-11-18T00:27 — Master aligned with production: subtree merge 1a3ce5b, paper_agent_server = perf-r byte for byte (SOURCE_SHA ffe5b9e74632), fast-forward, nothing else moved
- 2026-11-18T00:16 — Night 18-11 (part 2): morning switch-release script dry-run tested, real-run monitor, maintenance message date fixed, R narrowed on a branch (not released), rfc/047 table fill proposed
- 2026-11-17T23:10 — Night 17-11 (part 1): R + rfc/046 safe package live (ffe5b9e74632), watchdog E2 live, maintenance to 09:00 UTC, switch chain running; app b2001 released (install-at-opening, what's-new)
- 2026-11-16T06:09 — rfc/046 safe package LIVE 05:59 UTC: ab4adf63d1ce (perf f3c38e7, switches off, retrieval keys required), all checks passed; E3 backup installed by hand, E2 not
- 2026-11-16T05:47 — rfc/045 R (code rule for a bare "procedi" on a discussed line) measured 5 reps alternated against D: implicit 46/50 vs 44/50, A_i2 5/5 vs 3/5 under load and 4/5 each when idle; below the 47/50 bar, not released

<!-- Older entries: archive/session-0021.md (the latest archive). -->
