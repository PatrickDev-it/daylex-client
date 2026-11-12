# ADR 007 — Identità per byte e copertura verificabile dei fascicoli estesi

## Status
Accepted — 2026-11-02. Attua parte di RFC024; i limiti residui restano espliciti.

## Context
La deduplicazione testuale poteva associare originali distinti alla stessa prova.
I limiti PDF800/OCR200 escludevano pagine; il contesto selettivo non dimostrava analisi integrale.
Il caricamento desktop accumulava byte; DOCX e controlli generali avevano limiti di struttura e memoria.

## Decision
Identità SHA-256 dei byte; originali distinti anche con testo uguale.
PDF5000p e OCR sotto budget; qualità e riesame mirato, senza trasformare confidenza OCR in verità.
DOCX testuale strutturato e unità sezione; niente promessa di impaginazione Word.
App legge file su richiesta, massimo due upload globali; limiti40MiB/file e300documenti condivisi.
Verifiche sulle pagine citate; analisi con materiale limitato prima del caricamento in memoria.
Registro degli intervalli forniti con hash pagina/file; stato storico non prova comprensione attuale.
Gate circoscritto alle attestazioni esplicite di esame integrale del fascicolo, comune a chat e atti.
Nessun giudice semantico generalizzato; nessun training automatico sui documenti di benchmark.

## Consequences
Produzione8f4976748bc9,Windowsb9,verifica12/12;520testPython e307Flutter+1skip.
Corpus pubblicoCorteCCBYSA3.0:102file2852p; pagine2651→2852, marcatori5/8→8/8.
OCR201p sintetiche:200→201marcatori; export1001p conserva1001marcatori.
I risultati non dimostrano recall giuridico o SLA; PDF export resta in memoria e DOCX non è renderizzato da Word.
Restano code persistenti, OCR degradato/incorporato, uniformazione schede e analisi esaustiva a più passaggi.
Rapporto completo: docs/RAPPORTO-FASCICOLI-ESTESI-2026-11-02.txt.
Rollback codice: /opt/paperagent/api-backups/paperagent_server.20261102T211205Z; riavviare API e OCR.
Backup dati: /opt/paperagent/api-backups/checklist-b9/fascicoli-before.tgz; mai eliminare dati per rollback.
