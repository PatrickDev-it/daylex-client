<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
modules/ … 2 files, none ranked
practices/ … 7 files, none ranked
src/
  client/
    app/lib/
      features/document/
        export/
          export_model.dart                   2026-12-07
        model/
          document.dart                       2026-11-21
          style.dart                          2026-12-07
      l10n/
        app_it.arb                            2026-12-10
    release-notes.md                          2026-12-10
  server/
    contract/tool_cases.json                  2026-12-07
    daylex_server/
      agent/
        checks.py                             2026-12-12
        runs.py                               2026-12-12
        scheduler.py                          2026-12-12
      casefile/
        fascicolo.py                          2026-12-10
      kit/
        llm.py                                2026-12-12
      docsim.py                               2026-12-07
    evals/
      fidelity.py                             2026-12-08
      task_bench.py                           2026-12-12
    tests/
      test_call_phases.py                     2026-12-12
      test_conductor.py                       2026-12-12
      test_intake_slot.py                     2026-12-12
    AREA.md                                   2026-12-10
README.md                                     2026-12-10
… 4 more, none ranked
# 19 of 762 files are on this map — the rest are unranked, not hidden.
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

Daylex in produzione con rfc/116 dal 13-12 alle 00:47: server c79edbb9277d (Daylex 235b182), agent_providers 0.6.0, client v0.1.0-b5201. Controllo del rilascio verde, master spinto, rfc/116 archiviata.
- Il server sceglie lo slot di ogni generazione del 9B, sempre in fila con chi sta generando.
- Sul banco, due utenti insieme: 49-52 token/s contro 38, turni più corti del 20-26%; un utente solo invariato.
- Un prompt che deve lasciare il suo slot passa dalla RAM: 0,65 s invece di 5,3 s di rilettura.
Non ancora provato nell'app reale con due account insieme.
Resta una seconda causa, misurata: mentre uno slot legge un prompt lungo gli altri quasi si fermano (2 token/s); dipende dal batch di llama-server, che è una modifica al servizio.
Da guardare: un turno del planner uscito con errore dopo 20 minuti esatti, prima del rilascio. La manutenzione resta attiva con 2 esenzioni.

## Recent sessions

- 2026-12-12T23:49 — rfc/116 in produzione con l'OK dell'owner: server c79edbb9277d (Daylex 235b182), ogni generazione del 9B in slot in fila; master spinto, rfc/116 archiviata
- 2026-12-12T21:22 — rfc/116 costruita e misurata (server 235b182, non rilasciata): il server sceglie lo slot di ogni generazione del 9B, sempre in fila; due utenti insieme scrivono a 49-52 token/s contro 38 e i turni durano il 20-26% in meno
- 2026-12-12T18:33 — rfc/115 in produzione con il punto 4 (letture insieme, in slot vicini) e un controllo sui termini contati male: server fbc05ef481af (Daylex e774b99), banco 17/17; rfc/113, 114 e 115 archiviate
- 2026-12-12T15:27 — rfc/115 costruita e committata (server 7c5a41d, non rilasciata): Claude sceglie una ricetta e pochi campi, il server scrive il compito del 9B in uno scheletro unico; banco di 13 turni reali: 13/13 contro 9-10/13, tempo −28% (sotto il 40% dell'RFC)
- 2026-12-10T20:21 — Aggiorna i collegamenti locali ai moduli su C:
- 2026-12-10T12:38 — rfc/114 in produzione con l'OK dell'owner: server ebb085f5905a con agent_providers 0.6.0 e client v0.1.0-b5201 (dopo la correzione di un test instabile su macOS)
- 2026-12-10T11:30 — rfc/114: il turno si legge dall'alto in basso, il testo di Claude arriva in streaming e la bozza del 9B si scrive dal vivo; agent_providers 0.6.0 (server 0620af7, client 93d21b5, non rilasciati)
- 2026-12-10T03:06 — Risposte più semplici nell'app: ogni turno è una riga di lavoro, la risposta con i valori evidenziati, il risultato e le fonti chiuse; barra sopra la casella tolta. In produzione: server b6a72c9c2066 e client v0.1.0-b4801, con la console admin e rfc/113 § Piano
- 2026-12-10T02:05 — rfc/113 § Piano: Claude dice subito che cosa ha capito, distingue risposta e lavoro, spunta i passi e parla in prima persona; a Claude non arrivano più nomi di file né testi che non ha scritto lui; verde sul trainer, nulla committato
- 2026-12-10T01:45 — Console admin di nuovo online (link admin_dist perso da install.sh il 09-12) e The CTO esente dalla manutenzione; install.sh, rollout e release_check ora condividono la regola del link, la cancellazione di un account toglie la sua esenzione

<!-- Older entries: archive/session-0037.md (the latest archive). -->
