<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
practices/
  reusable-modules.md                         2026-12-04
  … 6 more, none ranked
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
            export_model.dart                 2026-11-24
          model/
            document.dart                     2026-11-21
            style.dart                        2026-11-23
        l10n/
          app_localizations.dart              2026-11-27
          app_localizations_en.dart           2026-11-27
          app_localizations_it.dart           2026-11-27
    site/fonts/
      Archivo.ttf                             2026-11-19
  modules/
    bounded_planner/
      README.md                               2026-12-04
    doc_extract/
      doc_extract/
        __init__.py                           2026-12-04
        docx.py                               2026-12-04
        formats.py                            2026-12-04
        guard.py                              2026-12-04
        libreoffice.py                        2026-12-04
        mail.py                               2026-12-04
      README.md                               2026-12-04
  server/ … 328 files, none ranked
… 5 more, none ranked
# 21 of 860 files are on this map — the rest are unranked, not hidden.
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

Daylex è in manutenzione senza data. Lo stato è LTS pulito: un solo ramo, master, con il codice del candidato misurato (9B Qwen3.5 + adattatore qwen3.5-9b-daylex-v1 sul server snello, LEAN_HARNESS); `check.py --host trainer` è verde.
Una sola RFC viva, rfc/064: il piano di rilascio. 001-063 sono archiviate con il loro verdetto; la regola di confine di rfc/063 resta in vigore.
Sul test mai visto il candidato fa 251/256 contro 60 della produzione, sullo sviluppo 244 contro 52, in run_evals 24+24 contro 12+12. Inkling e il Qwen 27B come scrittori sono peggiori; nessuna coppia locale ha battuto il 9B.
Ogni modello verticalizzato, con dati e ricetta, è conservato in sola lettura in /srv/daylex/models/vertical (catalogo in src/reports/docs/modelli-verticalizzati).
Mancano, prima di rilasciare: confronto per famiglia, scenari realistici oltre run_evals, la prova a 20 utenti, i termini del login condiviso del pianificatore e l'informativa. Il rilascio parte con l'OK dell'utente.

## Recent sessions

- 2026-12-07T12:11 — Riordino LTS: archivio dei modelli verticalizzati sul trainer, RFC 001-063 archiviate in rfc/064 unica viva, un solo ramo master (vert-20261127 unito), host ripulito
- 2026-12-05T13:26 — queue26 e queue27: sui 256 casi di test il 9B verticalizzato sul server snello fa 251 contro i 60 della produzione (+206 −3 con i run_evals); Inkling 219, Qwen 27B 236, nuovo LoRA da due insegnanti 240, tutti peggiori del 9B; sui run_evals Inkling è avanti (57 contro 48 su due corse, indizio)
- 2026-12-04T13:13 — doc_extract 0.3.0: limiti dal chiamante (Limits per chiamata e thread) e pagina OCR letta in parte che conserva il testo in sottofondo e nel riesame; vert-20261127 = fbda2f3, master locale f1d7032
- 2026-12-04T11:51 — doc_extract 0.2.0: PDF e foto pagina per pagina con il motore OCR del chiamante, fascicolo ne è l'adattatore; vert-20261127 = edaa952, master locale c807d22 con src/modules
- 2026-12-03T18:43 — queue24 e queue25 lette: Gemma 26B-A4B 405/512 da solo e nessun aiuto come revisore del 9B (228 contro 232, p=0,50); dalle 06:56 UTC l'orchestratore cloud non compone più il resoconto e invalida il controllo 9B + 9B
- 2026-12-02T23:56 — Inkling: cache f16 490/512 (+29 −17 su q4_0, p=0,10), precisione nativa 484 (p=0,39, 2,4× più lenta); Gemma 4 26B-A4B QAT scaricato e queue25 in attesa dietro queue24 (Gemma da solo e coppia 9B + Gemma)
- 2026-12-02T12:52 — Inkling nativo misurato sulla GPU intera: esperti ad anello sulla GPU, op offload a ub 2048, 14,46 GB al picco, 597 tok/s di prompt e 24,6 di generazione; queue24 partita su src32
- 2026-12-02T12:33 — Dossier dei modelli secondo la documentazione ufficiale (src/reports/docs/modelli-2026-12-02): 13 schede, note di ricerca, scarti trasversali di Daylex, ruoli dell'utente in rfc/050 e queue24 rivista
- 2026-12-02T11:44 — Insegnanti per architettura: Inkling è un MoE ad anello misurato a 2-3 bit con cache KV q4_0 e senza ragionamento; scaricato UD-Q8_K_XL, esperti in RAM troppo lenti nel prefill senza la GPU intera; serve l'OK a fermare daylex-llm
- 2026-12-02T06:47 — Insegnanti alla pari su src32: Inkling 478, Qwen 476 su 512 (+31 −29, p=0,90); complementari sulle famiglie, insieme coprono 507 casi; scelta e test incrociati all'utente

<!-- Older entries: archive/session-0029.md (the latest archive). -->
