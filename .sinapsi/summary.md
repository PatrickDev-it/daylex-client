<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
practices/ … 6 files, none ranked
src/
  client/
    app/
      assets/fonts/
        Arimo-Bold.ttf                        2026-11-21  edited this session
        Arimo-BoldItalic.ttf                  2026-11-21  edited this session
        Arimo-Italic.ttf                      2026-11-21  edited this session
        Arimo-OFL.txt                         2026-11-21  edited this session
        Arimo-Regular.ttf                     2026-11-21  edited this session
        Carlito-Bold.ttf                      2026-11-21  edited this session
        Carlito-BoldItalic.ttf                2026-11-21  edited this session
        Carlito-OFL.txt                       2026-11-21  edited this session
        Carlito-Regular.ttf                   2026-11-21  edited this session
        Cousine-OFL.txt                       2026-11-21  edited this session
        EBGaramond-Bold.ttf                   2026-11-21  edited this session
        EBGaramond-BoldItalic.ttf             2026-11-21  edited this session
      lib/
        features/document/
          export/
            export_model.dart                 2026-11-21  edited this session
          model/
            document.dart                     2026-11-21  edited this session
            style.dart                        2026-11-21  edited this session
        l10n/
          app_localizations.dart              2026-11-21  edited this session
          app_localizations_en.dart           2026-11-21  edited this session
          app_localizations_it.dart           2026-11-21  edited this session
    site/fonts/
      Archivo.ttf                             2026-11-19
  server/tests/
    test_document_style.py                    2026-11-21  edited this session
… 5 more, none ranked
# 20 of 790 files are on this map — the rest are unranked, not hidden.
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

Production runs server b1cdfe3e0e77 (f184cf9: rfc/051 formats, rfc/054 rename, rfc/055 style tools whose fields
the user names in any order) and app v0.1.0-b3201 (client main cf25b47: rfc/052 browser, rfc/053 the app trusts
its server's roots, rfc/054 Daylex everywhere with data moved on update, rfc/055 every part of the PDF styleable).
Both released 21-11 with the user's OK and verified (health source, admin, manifests and archive hashes). Production
stays in maintenance until Mon 23-11 09:30 Rome; timers end it and stop the test VMs. The root mirrors both areas
and `python check.py` is green; its tripwire now refuses any PaperAgent name outside rename-host.sh (until 28-11).
Open: browser audit notes, rfc/050 F1 and the admin key-rotation fix await the user. Development phase, dummy data.

## Recent sessions

- 2026-11-21T22:51 — Released with the user's OK: server f184cf9 (b1cdfe3e0e77, rfc/055 + field order) at 21:46 UTC and app v0.1.0-b3201 (client main cf25b47: rfc/053 roots, rfc/054 Daylex everywhere, rfc/055 page) at 22:45 UTC; root merged, tripwire names PaperAgent, adr/019 archived
- 2026-11-21T20:57 — rfc/053-055 built and verified, not released: the app trusts its own roots, PaperAgent renamed (host migrated, update tested in VMs), the agent styles the PDF; style schemas freed from llama's property order
- 2026-11-21T15:08 — rfc/052 browser released with the user's OK: app v0.1.0-b2901 (client main 816c721, root 7329e5c); real WebKit and WebView2 tested in CI; 2501→2901 self-update verified in the Windows VM
- 2026-11-21T13:45 — rfc/052 browser built and driven in VMs (Windows 11 WebView2, Ubuntu): 8 UX bugs fixed with failing-first tests; local commit c95b2f2 on browser-20261121, not released; macOS not run
- 2026-11-21T03:52 — Released with the user's OK: server 35e14f3604b3 (rfc/051) with LibreOffice on the host, app v0.1.0-b2501 on Windows/macOS/Linux, root src/client = client main a0e66f8; production still in maintenance until Mon 23-11 09:30
- 2026-11-21T02:30 — rfc/051 implemented locally (read everything, chunked uploads to 2 GiB/50,000 pages, app writes 9 formats + PDF/A-1b) and measured with evals: 50/52 vs baseline 43/52; production in maintenance until 23-11 09:30; NOT committed
- 2026-11-20T22:41 — rfc/051 W1: every PDF the client renders, preview included, is PDF/A-1b; veraPDF 1b passes 129/129 rules on 8 samples; local, NOT committed
- 2026-11-20T22:03 — rfc/051 proposed (formats: read everything, write md/txt/docx/xlsx/pdf-a/odf, each through its official validator); R0a DOCX hardening and the upload cap done locally with no per-user limit, NOT committed
- 2026-11-20T21:46 — WhatsApp removed from server and client; the export card now touches only PDFs the app wrote itself (audit points 1-2), tested locally, NOT committed
- 2026-11-20T21:23 — Security audit 20-11 (read-only): WhatsApp send without approval and a server-controlled export path in the client; a 400-byte DOCX and 200 MB uploads exhaust the server; nothing changed

<!-- Older entries: archive/session-0024.md (the latest archive). -->
