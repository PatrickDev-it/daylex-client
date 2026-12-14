# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (100 lines, ~4073 tokens) to archive/session-0037.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0037.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0037.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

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

<!-- sinapsi:entry 2026-12-14T02:21 -->
## 2026-12-14T02:21 — rfc/117 in produzione con l'OK dell'owner: server 54ccb153a65d (Daylex dc7cd25) alle 02:22 e client v0.1.0-b5501 alle 03:19 (dopo una correzione per il web); master spinto, rfc/117 archiviata

Obiettivo: rilascio di rfc/117 con l'OK esplicito dell'owner («ti do il mio OK»): prima il server, poi il client.
Server:
- l'albero di src/server committato è uguale a quello controllato (4ae7c0ca67d2), a parte il bit eseguibile noto di deploy/backup.sh;
- release_check prima: solo `source` diverso;
- bundle `git archive HEAD:src/server` con SHA256SUMS in /tmp/daylex-release.OdlsJ7, somma verificata sull'host;
- con activeRuns, generating e queued a 0: rollout-api.sh alle 02:22 (ora italiana); ritorno in
  /opt/daylex/api-backups/daylex_server.20261214T012251Z;
- /health: source 54ccb153a65d; api e i due servizi OCR attivi; sonda del planner ok (None);
- release_check dopo: tutto ok; le nuove rotte rispondono 401 senza token (una rotta inesistente 404);
- /tmp rimossa, nessuna unità rimasta.
Compatibilità con le app b5201 già installate: senza header tutto come prima; `call` delle bozze ignorato; una nuova
chiamata parte con `reset`.
Client:
- note di rilascio riscritte (7 righe, release_notes.read ok), commit 178199e;
- commit-tree sopra main f19fb2c (uguale a src/client prima della patch); PR #11.
- CI: Linux, Windows, macOS e updater verdi, e gli 8 test di test/document_export hanno girato per la prima volta
  (Linux 847 passati). Il job web è fallito: http_transport_web.dart non aveva `headers` sulla risposta.
- Errore riprodotto in locale con scripts/test-web.py. Correzione: `HttpHeaders.value` (indifferente alle maiuscole,
  come dart:io) e `HttpClientResponse.headers`; web_compatibility_test ora legge `X-Run-Id`.
- In locale: test web 6/6, `flutter build web --release` ok, analyze con fatal-infos pulito. Commit ac64dd0, PR
  aggiornata a 40d633a, tutta la CI verde.
- Fast-forward di main a 40d633a: PWA e desktop pubblicati, v0.1.0-b5501 Latest alle 03:19.
Il PWA è sulla stessa origine dell'API (Caddy daylex.it /app e /v1), quindi gli header nuovi non hanno bisogno di CORS.
Memoria: rfc/117 archiviata in archive/rfc-0018; una lezione sull'adattatore web. Master spinto (ac64dd0).
Aperto: prova nell'app reale (rete tolta durante un turno, Stop, export dell'assistente con la chat non in vista).
