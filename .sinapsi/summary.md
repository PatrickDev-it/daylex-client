<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
practices/ … 6 files, none ranked
src/client/
  .github/workflows/
    release.yml                               2026-11-21  edited this session
  app/
    assets/
      fonts/
        Inter-Bold.ttf                        2026-11-19
        Inter-Medium.ttf                      2026-11-19
        Inter-Regular.ttf                     2026-11-19
        Inter-SemiBold.ttf                    2026-11-19
      icc/
        LICENSE.txt                           2026-11-21  edited this session
        sRGB2014.icc                          2026-11-21  edited this session
    lib/
      core/platform/
        http_transport_web.dart               2026-11-21  edited this session
        retired_whatsapp.dart                 2026-11-21  edited this session
      features/
        agent/
          domain/
            document_tools.dart               2026-11-21  edited this session
          agent_controller.dart               2026-11-21  edited this session
        document/model/
          document.dart                       2026-11-19
      l10n/
        app_localizations.dart                2026-11-21  edited this session
        app_localizations_en.dart             2026-11-21  edited this session
        app_localizations_it.dart             2026-11-21  edited this session
    build_macos.sh                            2026-11-21  edited this session
  deploy/ … 2 files, none ranked
  scripts/ … 32 files, none ranked
  site/fonts/
    Archivo.ttf                               2026-11-19
    Inter-SemiBold.ttf                        2026-11-19
  tests/ … 4 files, none ranked
  web-tools/ … 5 files, none ranked
  PRODUCT.md                                  2026-11-21  edited this session
  README.md                                   2026-11-21  edited this session
  … 7 more, none ranked
.gitignore                                    2026-11-21  edited this session
… 4 more, none ranked
# 21 of 727 files are on this map — the rest are unranked, not hidden.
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

Production API 35e14f3604b3 (rfc/051 formats) has been live since 21-11 03:13 UTC, and app v0.1.0-b2501 since 03:48 UTC on Windows, macOS and Linux. The server reads every common legal format, including legacy Office via LibreOffice on the host, takes chunked uploads to 2 GiB and 50,000 pages, and has only global caps. The app writes PDF/A-1b plus docx/odt/rtf/txt/md/html/xlsx/ods/csv through export_file. WhatsApp is gone from both.
Evals on the exact released code: 48/52 and 398/420. On the shared scenarios, 44/48 against the production baseline's 43/48.
Root master carries both areas: src/server = fafc97d, src/client = client main a0e66f8. check.py passes: 1262 server tests, gen_dart current, tripwire 0.
Production is IN MAINTENANCE until Monday 23-11 09:30 Europe/Rome; a self-disabling systemd timer lifts it.
Awaiting the user's OK: rfc/050 F1 and the admin key fix. Follow-ups: R0b reader isolation, signature verification and PAdES, and the gen_dart header in the next client release.
Development phase with dummy data.

## Recent sessions

- 2026-11-21T03:52 — Released with the user's OK: server 35e14f3604b3 (rfc/051) with LibreOffice on the host, app v0.1.0-b2501 on Windows/macOS/Linux, root src/client = client main a0e66f8; production still in maintenance until Mon 23-11 09:30
- 2026-11-21T02:30 — rfc/051 implemented locally (read everything, chunked uploads to 2 GiB/50,000 pages, app writes 9 formats + PDF/A-1b) and measured with evals: 50/52 vs baseline 43/52; production in maintenance until 23-11 09:30; NOT committed
- 2026-11-20T22:41 — rfc/051 W1: every PDF the client renders, preview included, is PDF/A-1b; veraPDF 1b passes 129/129 rules on 8 samples; local, NOT committed
- 2026-11-20T22:03 — rfc/051 proposed (formats: read everything, write md/txt/docx/xlsx/pdf-a/odf, each through its official validator); R0a DOCX hardening and the upload cap done locally with no per-user limit, NOT committed
- 2026-11-20T21:46 — WhatsApp removed from server and client; the export card now touches only PDFs the app wrote itself (audit points 1-2), tested locally, NOT committed
- 2026-11-20T21:23 — Security audit 20-11 (read-only): WhatsApp send without approval and a server-controlled export path in the client; a 400-byte DOCX and 200 MB uploads exhaust the server; nothing changed
- 2026-11-20T21:02 — rfc/050 channel clarified: dev phase with dummy data; invited preview sessions via the Ultra API credit, owner's dev runs via setup-token; Agent SDK lockdown and no-persistence settings researched; concealment from Anthropic declined
- 2026-11-20T20:55 — Research: running preview sessions through the Claude Ultra subscription login is outside Anthropic's terms; the allowed route is Ultra's $200/month API credit plus the Agent SDK with an API key (rfc/050 addendum)
- 2026-11-20T20:49 — rfc/050 proposed: Claude as the brain, a local 9B as the only reader of documents, one outbound boundary, 20 preview participants on the same GPU; nothing built
- 2026-11-20T14:39 — Admin "Nuova chiave": the replaced key vanished unseen (delivered before the panel closed); fixed and tested locally, NOT published

<!-- Older entries: archive/session-0023.md (the latest archive). -->
