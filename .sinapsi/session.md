# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (100 lines, ~4073 tokens) to archive/session-0037.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0037.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 2 from archive/session-0037.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-12T21:22 -->
## 2026-12-12T21:22 — rfc/116 costruita e misurata (server 235b182, non rilasciata): il server sceglie lo slot di ogni generazione del 9B, sempre in fila; due utenti insieme scrivono a 49-52 token/s contro 38 e i turni durano il 20-26% in meno

Obiettivo: chiudere il punto lasciato aperto da rfc/115, due utenti insieme che cadono in slot a caso e scrivono a metà velocità.
Prima le sonde sul 9B di produzione, fermo, con prompt sintetici. Hanno smentito il motivo del rinvio: un prompt il cui slot passa a un altro torna dalla RAM in qualunque slot (43 000 token in 0,65 s). Il sorgente della build in produzione (commit 15fcfc7, `cache_idle_slots`) spiega il caso che resta: uno slot fermo va in RAM solo quando parte un altro compito.
Cambiato in `agent/scheduler.py`: `Scheduler._place` sceglie lo slot di ogni generazione con cinque regole in ordine (fila con chi genera, slot che tiene il prompt della conversazione, non la casa di un'altra conversazione recente, vicino a quelle case, il più vecchio). Chi genera adesso = slot piazzati qui più quelli che `/slots` dice occupati.
`Scheduler._set_aside` e `LlmClient.set_aside`: una richiesta da un token nello slot lasciato manda il suo prompt in RAM. `Scheduler.row`, `_free_row`, `_in_row` e `_held` tolti; il conduttore non mette più da parte una fila.
`RunMetrics.account` scrive `slot` in ogni chiamata del log delle corse. `evals/task_bench.py --users N` fa girare N turni alla volta, ciascuno con le sue righe di log e le sue chiamate (ContextVar), e trova le corse per sessione.
Test: `tests/test_intake_slot.py` riscritto (vicini a turno, una fila con ciò che genera il server, `/slots` muto, case recenti, set-aside); ritoccati test_conductor, test_call_phases e la controfigura ScriptedModel.
Verifica: `python check.py --host trainer`, albero cd7371e18fd2, server 1921 passati e 19 saltati, moduli 392, verde.
Banco a due utenti, due giri a ordine invertito: base 268,6 s e 263,8 s, 38,3 e 38,0 tok/s, 23/38 e 20/36 chiamate sotto 45 tok/s; nuovo 217,9 s e 202,1 s, 48,8 e 52,0 tok/s, 13/43 e 6/36. Somma dei turni 409,5 e 373,9 s contro 513,9 e 504,3.
Con il nuovo albero ogni sovrapposizione è stata in una sola fila; le chiamate lente rimaste hanno tutte accanto un vicino che leggeva.
Un utente solo: 349,7 s e 57,9 tok/s contro 362,3 s e 57,8; cache 68% contro 69%; 15/17 entrambi. I casi falliti cambiano a ogni giro in entrambi gli alberi: sviste del 9B (pagina sbagliata, riassunto in JSON, totale sbagliato), lette una per una.
Sonda del set-aside attraverso lo Scheduler sul server vero: con, 13 057 token su 13 081 in cache e 0,65 s; senza, nessuno in cache, 5,3 s, e l'altra generazione perde gli stessi 5 s.
Scoperto e misurato, non risolto: mentre uno slot legge un prompt gli altri scrivono 2,1 token/s (`--batch-size 2048`): accanto a una lettura di 21 000 token (8,4 s) una generazione ha scritto 18 token.
Aperto: il rilascio in produzione aspetta l'OK dell'owner; il batch di llama-server è una modifica al servizio.
Le tre lezioni aggiunte sono in italiano e su righe lunghe (avviso PROSE-LINE): il resto del file è in inglese a 120 colonne.

<!-- sinapsi:entry 2026-12-12T23:49 -->
## 2026-12-12T23:49 — rfc/116 in produzione con l'OK dell'owner: server c79edbb9277d (Daylex 235b182), ogni generazione del 9B in slot in fila; master spinto, rfc/116 archiviata

Obiettivo: commit e rilascio in produzione di rfc/116, con l'OK esplicito dell'owner («si fai commit e release in production»).
Prima del rilascio: `git rev-parse` dei due sottoalberi di src/server e `git diff --raw`: l'albero controllato cd7371e18fd2 e HEAD differiscono solo per il bit eseguibile di deploy/backup.sh, quindi il server committato è quello controllato (1921 passati).
Memoria della costruzione committata a parte (1ae1aae).
Rilascio: bundle `git archive HEAD:src/server` con SHA256SUMS in /tmp/daylex-release.* sul trainer, somma verificata lì.
/health prima: fbc05ef481af, activeRuns 0, generating 0; `/slots` tutti fermi.
`rollout-api.sh` alle 00:47 ora italiana del 13-12: «API source installed», cartella di ritorno /opt/daylex/api-backups/daylex_server.20261212T234725Z.
/health dopo: ok, source c79edbb9277d, 4 slot, plannerProvider claude; daylex-api, daylex-ocr e daylex-ocr-model attivi.
`conductor.probe("/run/daylex-planner.sock")` senza errori. `sudo -u daylex-api` da solo non basta (permesso negato sul socket: il gruppo daylex-planning viene dall'unità): la sonda va lanciata con `sudo -n systemd-run --wait --pipe --collect --nice=19 -p User=daylex-api -p SupplementaryGroups=daylex-planning`.
`python scripts/release_check.py --host trainer --hold released`: ok source, venvs, units, files, hold, console.
La /tmp del rilascio è stata rimossa e non resta nessuna unità di sonda.
Push: il remoto si chiama `daylex-client`, non origin; `git push daylex-client master` 264e3cd..1ae1aae.
rfc/116 archiviata in archive/rfc-0017 con verdetto «decided, built and released».
Osservato, non indagato: un'unità daylex-planner@ è in stato failed, partita alle 23:48 e uscita con codice 120 dopo 20 minuti esatti (00:08), sotto il server precedente e prima del rilascio. Ha l'aspetto di un turno fermo fino al tempo massimo.
Non fatto: nessuna prova nell'app reale con due account insieme; la manutenzione resta attiva con 2 esenzioni.
Aperto: la lettura che ferma gli altri slot (`--batch-size` di llama-server), modifica al servizio che richiede un OK.

<!-- sinapsi:entry 2026-12-14T01:17 -->
## 2026-12-14T01:17 — rfc/117 costruita e verificata (server dc7cd25, client 1ba51ef, non rilasciati): una corsa sopravvive alla caduta della connessione, la chat la disegna l'app, gli export dell'assistente vanno in Download senza finestra; chiusi i 16 punti dello scan UI/agente/export

Obiettivo: chiudere tutti i 16 punti dello scan su comunicazione UI↔agente, allineamento progressivo, UX ed export, a livello LTS, con rfc/117 per i confini che si spostano.
Server (dc7cd25): agent/feeds.py tiene ogni riga NDJSON di una corsa chiesta con `X-Run-Resume: 1`; la risposta porta
`X-Run-Id`; `GET /v1/agent/runs/{sid}/events?run=&after=` rilegge dalla riga n (404 se la corsa non c'è più);
`POST .../stop {"run"}` la ferma subito (risponde `{"stopped": false}` se non la trova); senza header tutto come prima.
Bozze del 9B per chiamata (`call`) con i livelli dei titoli; gen_dart rigenerato.
Client (1ba51ef):
- la ripresa dopo una caduta prova a 1, 2, 4, 8 e poi ogni 15 s per 120 s; una riga illeggibile si richiede una volta;
  lo Stop arriva al server anche quando la corsa finisce in errore;
- ChatLog e Transcript sostituiscono il pacchetto della chat: l'agente non è più un utente, nulla si sposta sotto chi legge,
  le chiavi sono alla radice, una carta aperta o chiusa dall'utente resta così (keep-alive, non PageStorage);
- Invio durante un turno conserva il testo; Annulla torna disponibile dopo un annulla annullato ("Ripristinato");
- export:
  - nome di file sicuro (spazi al posto dei caratteri vietati, 120 rune), mai sovrascritto;
  - stato visibile, doppio clic bloccato (ExportStop.busy);
  - ordine: posizione, poi revisione di quella versione (in cache, riprovata una volta), poi scrittura;
  - gli export dell'assistente vanno in Download senza finestra (la finestra solo se manca la cartella);
  - DocLanguage tiene lingua, A4, `;` del CSV e BOM;
  - le immagini sono transcodificate (dipendenza `image`) invece che segnaposto;
- ApprovalCard con etichetta, MatrixCard aperta, stringhe in ARB, passi silenziosi decisi dal server (`quiet`).
- scripts/test.sh del rilascio: ora esegue anche test/document_export (8 file mai eseguiti in CI dal 21-11).
Verifica:
- `python check.py --host trainer` (albero 4ae7c0ca67d2): server 1930 passati e 19 saltati; moduli 49+48+392;
  ruff ok; gen_dart corrente; tripwire 0.
- Flutter locale a BelowNormal: 859 passati, 8 saltati, 1 fallito (server_trust_test: manca openssl su Windows,
  non dipende da questa patch). `flutter analyze` pulito.
- Il test della carta aperta fallisce senza il keep-alive (provato e ripristinato).
- La lista di test.sh, provata a secco: 67 file (62 + 8 − 3 esclusi).
Aperto: rilascio (prima il server, poi il client) e prova nell'app reale togliendo la rete durante un turno.
