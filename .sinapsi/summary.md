<!-- sinapsi:start v0.3.1 — kept current automatically by Sinapsi — refreshed on every build and by the watcher whenever files or folders are created, moved or deleted. No command to run; edits between these markers are replaced -->
```
# ranked map, not a listing: the largest, most-connected and most-recently-touched code,
# the 3 newest docs, and anything new. Dates are last-modified.
modules/ … 2 files, none ranked
practices/ … 7 files, none ranked
src/
  client/
    app/
      lib/
        features/
          agent/
            agent_controller.dart             2026-12-10
            tool_runner.dart                  2026-12-10
          document/
            export/
              export_model.dart               2026-12-07
            model/
              document.dart                   2026-11-21
              style.dart                      2026-12-07
        l10n/
          app_it.arb                          2026-12-10
      test/
        assistant_actions_test.dart           2026-12-10
        protocol_test.dart                    2026-12-10
        refactor_app_ui_test.dart             2026-12-10
        tool_runner_test.dart                 2026-12-10
    release-notes.md                          2026-12-10  edited this session
  server/
    contract/tool_cases.json                  2026-12-07
    daylex_server/
      agent/
        checks.py                             2026-12-08
        runs.py                               2026-12-10
      casefile/
        fascicolo.py                          2026-12-10
      docsim.py                               2026-12-07
    evals/
      fidelity.py                             2026-12-08
    AREA.md                                   2026-12-10
README.md                                     2026-12-10
… 4 more, none ranked
# 19 of 752 files are on this map — the rest are unranked, not hidden.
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

Daylex: rfc/113 è in produzione dal 10-12.
- Claude (Opus, abbonamento del proprietario, all-authenticated) orchestra ogni turno: legge la richiesta come scritta
  e dà al 9B un compito alla volta con gli strumenti leggi, scrivi e modifica.
- Il 9B non vede mai il messaggio dell'avvocato. I risultati tornano a Claude come esiti e nomi di variabili; l'app
  mostra i valori.
- L'app esegue le azioni dell'assistente: documento nuovo, elenco e pannello, browser, vai a pagina.
- In produzione: server f8976557f123, client v0.1.0-b4601, agent_providers 0.5.0; bounded_planner è fuori.
  release_check è tutto ok. La manutenzione resta attiva, con 2 esenzioni.
- Prossimi passi:
  - provare le azioni nell'app reale;
  - decidere della ripetizione a coppia;
  - cifrare i valori nell'app;
  - portare in streaming la risposta di Claude;
  - rigenerare la libreria prima dell'08-01-2027.

## Recent sessions

- 2026-12-10T01:24 — rfc/113 in produzione: commit, release del client v0.1.0-b4601 e deploy del server f8976557f123
- 2026-12-10T00:45 — rfc/113 costruita: Claude orchestra con strumenti e variabili, il 9B riceve solo compiti, l'app mostra i valori e esegue le azioni; verde sul trainer, nulla committato né rilasciato
- 2026-12-09T22:52 — Audit in sola lettura della comunicazione Claude↔9B e della chiarezza degli strumenti: in ibrido si perdono gli esiti testuali del server e gli hook lavorano su una chat nascosta; leve in ordine
- 2026-12-09T20:54 — Rilasciato con l'OK dell'utente il client v0.1.0-b4402 (Latest): updater Windows riparato per macchine lente e immagine runner 20261207; main di daylex-client a 5fd2404 (Daylex 30a6fe4)
- 2026-12-09T18:15 — Updater Windows riparato sull'immagine runner 20261207: finestra senza JSON (1-3 s), installer che risponde subito, attese 30/10 s; PR daylex-client #6 verde, merge = release in attesa di OK (7aae513)
- 2026-12-09T15:03 — Rilasciati con l'OK dell'utente: server 33108f4f9300 in produzione (domande in chat, nulla aperto, modifiche ripetute) e client v0.1.0-b3702 (risposta aperta sotto «Risposta»); CI del client riparata (pnpm, pacchetti, test web)
- 2026-12-09T13:25 — Prova su Mac del 09-12: cinque cause trovate e corrette (risposta nascosta, export con nulla aperto, modifiche ripetute, domande scritte nel documento, richieste di mostrare lette come modifiche); 7/7 domande ora in chat (1486c9c, ff72db8, fc03d6b)
- 2026-12-09T12:32 — rfc/064 rilasciata: sospensione tolta, Daylex acceso con libreria e indice 41df681d, sorgente a HEAD, snapshot dicembre-rilascio; release check ora confronta unità e drop-in con deploy/ (379ea74)
- 2026-12-09T12:07 — rfc/064 punto 3: libreria legale di dicembre 41df681d dalla pipeline, misurata pari a novembre e installata dietro la sospensione; decisioni dell'utente e regola di AGENTS.md (e202574, bb1c0bd, f0db673)
- 2026-12-09T10:45 — rfc/064 punto 4: la configurazione 4 × 65536 installata, misurata e provata nel ritorno a novembre; sei difetti di deploy corretti; il rilascio aspetta la libreria legale (10dcd0e, cc2cd32, 19285fe)

<!-- Older entries: archive/session-0035.md (the latest archive). -->
