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
      casefile/
        fascicolo.py                          2026-12-10
        provenance.py                         2026-12-12
      legal/
        terms.py                              2026-12-12
      docsim.py                               2026-12-07
    evals/
      fidelity.py                             2026-12-08
    tests/
      test_conductor.py                       2026-12-12
      test_intake_slot.py                     2026-12-12
      test_provenance.py                      2026-12-12
      test_text_primitives.py                 2026-12-12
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

Daylex in produzione dal 12-12 alle 19:31: server fbc05ef481af (Daylex e774b99) con agent_providers 0.6.0, client v0.1.0-b5201.
rfc/113, rfc/114 e rfc/115 sono costruite, rilasciate e archiviate (archive/rfc-0016).
- Claude orchestra con strumenti e variabili; sceglie una ricetta e pochi campi, il server scrive il compito del 9B.
- Le letture indipendenti partono insieme (`leggi_insieme`), in slot vicini del 9B: 54-58 token/s ciascuna.
- Un termine contato male è rifiutato con il giorno del calendario, in qualunque frase sia scritto.
- Banco di 17 turni reali: 17/17 contro 15/17; controlli sul trainer 1922 passati, release_check verde.
Il tempo di un turno è −28% rispetto a prima di rfc/115, non −40%: lo decidono i giri di Claude e il compito più lungo.
Prossimo: prova nell'app reale, poi una RFC per mettere in fila ogni generazione (due utenti insieme). La manutenzione resta attiva con 2 esenzioni.

## Recent sessions

- 2026-12-12T18:33 — rfc/115 in produzione con il punto 4 (letture insieme, in slot vicini) e un controllo sui termini contati male: server fbc05ef481af (Daylex e774b99), banco 17/17; rfc/113, 114 e 115 archiviate
- 2026-12-12T15:27 — rfc/115 costruita e committata (server 7c5a41d, non rilasciata): Claude sceglie una ricetta e pochi campi, il server scrive il compito del 9B in uno scheletro unico; banco di 13 turni reali: 13/13 contro 9-10/13, tempo −28% (sotto il 40% dell'RFC)
- 2026-12-10T20:21 — Aggiorna i collegamenti locali ai moduli su C:
- 2026-12-10T12:38 — rfc/114 in produzione con l'OK dell'owner: server ebb085f5905a con agent_providers 0.6.0 e client v0.1.0-b5201 (dopo la correzione di un test instabile su macOS)
- 2026-12-10T11:30 — rfc/114: il turno si legge dall'alto in basso, il testo di Claude arriva in streaming e la bozza del 9B si scrive dal vivo; agent_providers 0.6.0 (server 0620af7, client 93d21b5, non rilasciati)
- 2026-12-10T03:06 — Risposte più semplici nell'app: ogni turno è una riga di lavoro, la risposta con i valori evidenziati, il risultato e le fonti chiuse; barra sopra la casella tolta. In produzione: server b6a72c9c2066 e client v0.1.0-b4801, con la console admin e rfc/113 § Piano
- 2026-12-10T02:05 — rfc/113 § Piano: Claude dice subito che cosa ha capito, distingue risposta e lavoro, spunta i passi e parla in prima persona; a Claude non arrivano più nomi di file né testi che non ha scritto lui; verde sul trainer, nulla committato
- 2026-12-10T01:45 — Console admin di nuovo online (link admin_dist perso da install.sh il 09-12) e The CTO esente dalla manutenzione; install.sh, rollout e release_check ora condividono la regola del link, la cancellazione di un account toglie la sua esenzione
- 2026-12-10T01:24 — rfc/113 in produzione: commit, release del client v0.1.0-b4601 e deploy del server f8976557f123
- 2026-12-10T00:45 — rfc/113 costruita: Claude orchestra con strumenti e variabili, il 9B riceve solo compiti, l'app mostra i valori e esegue le azioni; verde sul trainer, nulla committato né rilasciato

<!-- Older entries: archive/session-0036.md (the latest archive). -->
