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
            agent_controller.dart             2026-12-10  edited this session
            chat_cards.dart                   2026-12-10  edited this session
            turn_progress.dart                2026-12-10  edited this session
          document/
            export/
              export_model.dart               2026-12-07
            model/
              document.dart                   2026-11-21
              style.dart                      2026-12-07
        l10n/
          app_it.arb                          2026-12-10  edited this session
        ui/chat/components/
          agent_markdown.dart                 2026-12-10  edited this session
          progress_timeline.dart              2026-12-10  edited this session
      test/
        legal_cards_test.dart                 2026-12-10  edited this session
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
# 19 of 755 files are on this map — the rest are unranked, not hidden.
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

Daylex è in produzione con rfc/113 completo. Claude orchestra ogni richiesta: dice che cosa ha capito, distingue una risposta da un lavoro, spunta il piano e parla in prima persona. Il 9B esegue un compito alla volta e a Claude tornano solo variabili. Server b6a72c9c2066 sul trainer, con la console admin tenuta da una sola regola. App v0.1.0-b4801. Nell'app un turno si legge come una conversazione:
- una riga di lavoro con il piano, che a fine turno si chiude in «Fatto in …»;
- la risposta in Markdown, con importi, date e nomi evidenziati;
- un risultato;
- norme e fonti chiuse.
La barra sopra la casella non c'è più. Manutenzione attiva con 2 esenzioni. Aperti:
- la prova nell'app reale;
- la cifratura dei valori;
- lo streaming della risposta di Claude;
- la ripetizione a coppia;
- per ultimo, il fine-tuning del 9B in italiano.

## Recent sessions

- 2026-12-10T03:06 — Risposte più semplici nell'app: ogni turno è una riga di lavoro, la risposta con i valori evidenziati, il risultato e le fonti chiuse; barra sopra la casella tolta. In produzione: server b6a72c9c2066 e client v0.1.0-b4801, con la console admin e rfc/113 § Piano
- 2026-12-10T02:05 — rfc/113 § Piano: Claude dice subito che cosa ha capito, distingue risposta e lavoro, spunta i passi e parla in prima persona; a Claude non arrivano più nomi di file né testi che non ha scritto lui; verde sul trainer, nulla committato
- 2026-12-10T01:45 — Console admin di nuovo online (link admin_dist perso da install.sh il 09-12) e The CTO esente dalla manutenzione; install.sh, rollout e release_check ora condividono la regola del link, la cancellazione di un account toglie la sua esenzione
- 2026-12-10T01:24 — rfc/113 in produzione: commit, release del client v0.1.0-b4601 e deploy del server f8976557f123
- 2026-12-10T00:45 — rfc/113 costruita: Claude orchestra con strumenti e variabili, il 9B riceve solo compiti, l'app mostra i valori e esegue le azioni; verde sul trainer, nulla committato né rilasciato
- 2026-12-09T22:52 — Audit in sola lettura della comunicazione Claude↔9B e della chiarezza degli strumenti: in ibrido si perdono gli esiti testuali del server e gli hook lavorano su una chat nascosta; leve in ordine
- 2026-12-09T20:54 — Rilasciato con l'OK dell'utente il client v0.1.0-b4402 (Latest): updater Windows riparato per macchine lente e immagine runner 20261207; main di daylex-client a 5fd2404 (Daylex 30a6fe4)
- 2026-12-09T18:15 — Updater Windows riparato sull'immagine runner 20261207: finestra senza JSON (1-3 s), installer che risponde subito, attese 30/10 s; PR daylex-client #6 verde, merge = release in attesa di OK (7aae513)
- 2026-12-09T15:03 — Rilasciati con l'OK dell'utente: server 33108f4f9300 in produzione (domande in chat, nulla aperto, modifiche ripetute) e client v0.1.0-b3702 (risposta aperta sotto «Risposta»); CI del client riparata (pnpm, pacchetti, test web)
- 2026-12-09T13:25 — Prova su Mac del 09-12: cinque cause trovate e corrette (risposta nascosta, export con nulla aperto, modifiche ripetute, domande scritte nel documento, richieste di mostrare lette come modifiche); 7/7 domande ora in chat (1486c9c, ff72db8, fc03d6b)

<!-- Older entries: archive/session-0035.md (the latest archive). -->
