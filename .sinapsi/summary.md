<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
.github/ … 2 files, none ranked
diagnostics/github-source/paper_agent_server/paperagent_server/
  admin/ … 5 files, none ranked
  legal/ … 20 files, none ranked
  fascicolo.py                                2026-11-07
  … 64 more, none ranked
docs/
  adr/ … 2 files, none ranked
  audit-qwen-rag-2026-11-04/ … 10 files, none ranked
  avvio-produzione-2026-11-05/ … 7 files, none ranked
  benchmark-multiarea-2026-11-04/ … 38 files, none ranked
  desktop-backtest-2026-11-07/
    ESITO.txt                                 2026-11-07
  desktop-readiness-2026-11-07/ … 4 files, none ranked
  diagnosi-calibrato-2026-11-05/ … 46 files, none ranked
  diagnosi-q3-2026-11-05/ … 72 files, none ranked
  lora-piano-2026-11-05/ … 8 files, none ranked
  phase0-qwen-rag-2026-11-04/ … 21 files, none ranked
  q8-esperimento-2026-11-04/ … 49 files, none ranked
  recupero-normativo-2026-11-05/ … 74 files, none ranked
  rfc/ … 1 file, none ranked
  t02-t04-2026-11-04/
    normattiva-terms.js                       2026-11-04
  t03-2026-11-04/ … 44 files, none ranked
  t03-t06-t05-2026-11-04/ … 68 files, none ranked
  training-compressione-2026-11-04/ … 5 files, none ranked
  ui-progressiva-2026-11-04/ … 44 files, none ranked
  valutazione-architettura-2026-11-05/ … 6 files, none ranked
  … 27 more, none ranked
download_site/
  tools/ … 121 files, none ranked
  site.caddy                                  2026-11-12  edited this session
  … 12 more, none ranked
model-bench-archive/ … 1 file, none ranked
output/ … 8 files, none ranked
paper_agent/lib/features/agent/data/
  http_agent_client.dart                      2026-11-12
  … 2 more, none ranked
paper_agent_server/
  contract/ … 1 file, none ranked
  deploy/
    LEGAL-SOURCES.md                          2026-11-11
    llm.env                                   2026-11-12
    paperagent-llm.service                    2026-11-12
  evals/
    out/deployed-package/paperagent_server/
      fascicolo.py                            2026-10-28
    BASELINE.md                               2026-11-12
  paperagent_server/
    app.py                                    2026-11-12
    fascicolo.py                              2026-11-04
    protocol.py                               2026-11-04
  scripts/ … 7 files, none ranked
  tests/
    test_body_admission.py                    2026-11-12
  … 1 more, none ranked
paperagent-backup/
  t02-base-raw/ … 3 files, none ranked
  t02-state/generations/
    b9a7ea51a3c024718a3d7ca1e6ef72d27b3dd73478f3490b53cf459a6ff843be/
      legal.sqlite                            2026-11-04
    c8b82bb838ec592311f6796042ff70a18a4ccb864374727c1e9585dfee70a653/
      legal.sqlite                            2026-11-04
    fd905d62a731f69217db3db394b510f209032a5ea201b315421e82ca3ca20bab/
      legal.sqlite                            2026-11-04
  t03-state/generations/
    03e7ae31b200075a174522d7d1081bb4e4b1087b87f641024c63fa7b48fe1b0c/
      legal.sqlite                            2026-11-04
    a3b48457e1c46346740d8f461ef2989a6ea9e818fa85e6a071d02ab3253f0ee5/
      legal.sqlite                            2026-11-04
    c8b82bb838ec592311f6796042ff70a18a4ccb864374727c1e9585dfee70a653/
      legal.sqlite                            2026-11-04
  … 2 more, none ranked
practices/ … 7 files, none ranked
… 13 more, none ranked
# 20 of 3070 files are on this map — the rest are unranked, not hidden.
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

Daylex production API runs 064a9c87a693: rfc/040 verified sentence streaming, answerNow after closed consultations, progress lines with word counts, CASE_PREWARM. An external audit confirmed the deploy and found 3 claims without tests. Tests were added in b4cb1dc and each new test fails under its mutant. The audit also found overclaims: answerNow is not yet seen in a real run, and first-text times from the preview account are 17-41 s, not the bench's 3-11 s. The real-run reply_provenance repair rate (3/6) is the main open quality signal. The app's typewriter reveal and wide column wait on branch chat-typed-wide for the user's release OK. The server's only git history sits in a scratchpad with no remote (rfc/038 pending), and the user must choose its durable home. Admin console experience is live (6fd1fd7).

## Recent sessions

- 2026-11-12T15:31 — External audit of the 12 Nov server fixes: 3 untested claims now have tests (b4cb1dc), warm-up rate corrected, lessons rewrite losses restored, overclaims recorded
- 2026-11-12T15:24 — App: streamed reply typed in a word at a time and chat column widened 760→up to 1180 px; committed on local branch chat-typed-wide (439eaa6), NOT published
- 2026-11-12T15:11 — Validation report triaged and applied: answerNow ends the consult loop, progress lines with word counts, CASE_PREWARM live; sintesi trim refuted; rfc/041 proposed
- 2026-11-12T15:06 — Admin experience refoundation LIVE on admin.daylex.it (main 6fd1fd7, user OK), files verified identical
- 2026-11-12T15:01 — Admin experience refoundation on branch admin-experience (8547c4e, 6fd1fd7): attention list, instant filters, undo, guarded key; NOT published
- 2026-11-12T14:18 — rfc/040 live: chat reply streamed a verified sentence at a time (first text 9-25 s → 3.6-10.9 s), six adversarial review rounds, STREAM_REPLY=on
- 2026-11-12T11:38 — Admin "Come funziona": mind map with draggable nodes and shared layout, review fixes, published live without CI (main 9f8b585)
- 2026-11-12T11:11 — rfc/039 deployed: no fixed reply; unclear reaches the agent; a model (main, Gemma CPU fallback in parallel) writes every refusal and interruption
- 2026-11-12T11:00 — Stress test of the live agent (32 cases, idle window) and admin "Come funziona Daylex" explainer: backend deployed, frontend on branch awaiting CI/merge
- 2026-11-12T10:25 — Scansione di latenza e risposta "di botto" sul pacchetto deployato (rev 20eb89b3564b): solo analisi, nessuna modifica

<!-- Older entries: archive/session-0017.md (the latest archive). -->
