# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (173 lines, ~4438 tokens) to archive/session-0036.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0036.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-10T20:21 -->
## 2026-12-10T20:21 — Aggiorna i collegamenti locali ai moduli su C:

Verificati tutti e sette i target su C: dopo il trasferimento.
Verificata la sintassi JSON di `.claude/settings.local.json`.

<!-- sinapsi:entry 2026-12-12T15:27 -->
## 2026-12-12T15:27 — rfc/115 costruita e committata (server 7c5a41d, non rilasciata): Claude sceglie una ricetta e pochi campi, il server scrive il compito del 9B in uno scheletro unico; banco di 13 turni reali: 13/13 contro 9-10/13, tempo −28% (sotto il 40% dell'RFC)

Obiettivo: compiti al 9B piccoli, verticali e serviti (richiesta dell'owner), misurati con test reali sul trainer.
Costruito: agent/recipes.py con 34 ricette (12 di lettura, 19 di scrittura, 3 di modifica) e `Brief.render`, lo scheletro unico del compito scritto in codice (COMPITO/OBIETTIVO, MATERIALE, DATI DELL'AVVOCATO, COME PROCEDI, IN PARTICOLARE, REGOLE, ERRORI DA EVITARE, FORMA, PRIMA DI CONSEGNARE CONTROLLA).
catalog.py: leggi, scrivi_documento e modifica_documento prendono `ricetta` e `obiettivo` più materiale, dati, istruzioni, vincoli, forma, norme; il `compito` libero non c'è più. Il prompt di Claude chiede un piano snello: una domanda è un solo leggi.
Le fasi di una corsa (norme verificate, guide di redazione, analisi del fascicolo, critica) le decidono i flag della ricetta e `norme`, non più regex sulle parole del compito.
Banco evals/task_bench.py: 13 turni sintetici con Claude e 9B veri sul trainer, HEAD (base) contro albero di lavoro (cand); dodici corse complete.
Difetti trovati dal banco e corretti nel prodotto, ognuno con un test che nomina il caso:
- il blocco dei giorni scrive il giorno in cui scade il termine (festivo e variante feriale) e non misura un termine che la richiesta concede («con un termine di 15 giorni» diventava una scadenza delle fatture);
- la provenienza accetta l'aritmetica mostrata (totali di importi elencati, prodotti, scadenze, differenze tra importi del caso);
- un rifiuto dice quali parole e che cosa fare: la citazione non trovata, gli addendi di un totale, la somma giusta degli importi elencati quando il totale è sbagliato;
- una pagina riscritta identica è rifiutata (era stata accettata 17 volte);
- `valori`: estrazione come stringhe (il campo nullable produceva «null»), nome rifiutato con il motivo.
Verifica: `python check.py --host trainer` sull'albero e59ad13a86b9: 1899 passati, 19 saltati, moduli 392, ruff e tripwire OK.
Banco, ultime tre corse: cand 13/13 (531,6 / 468,0 / 484,4 s), base 9-10/13 (583,5 / 567,3 / 678,4 s). Media di 12 corse: 491,9 s contro 682,9 s, −28%.
Giudice alla cieca su full12 (risposte mescolate, chiave aperta dopo): cand preferito in 9 casi, base in 2 (cronologia, quesito), 2 pari; correttezza 3,9 contro 3,5, completezza 4,4 contro 3,8, aderenza 4,0 contro 2,8.
Il criterio dell'RFC sul tempo (almeno −40%) NON è raggiunto: il candidato è più veloce in lettura ma scrive documenti più lunghi e la base risponde ai quesiti di diritto senza il 9B.
Non costruito: punto 4 (compiti in parallelo sugli slot liberi del 9B), che è la leva rimasta per il tempo.
Aperto dal giudice: termini contati all'indietro e in mesi, durate non confrontate con la pagina citata, norme superflue nella diffida, «parere breve» troppo lungo, righe fuori ordine in una cronologia.
Commit: server 7c5a41d per percorso; memoria in un commit a parte. Nessun deploy: serve l'OK dell'owner.
rfc/115 riscritta con tabella e punti aperti; lessons: cinque righe del 12-12 (e due righe lunghe mandate a capo).

<!-- sinapsi:entry 2026-12-12T18:33 -->
## 2026-12-12T18:33 — rfc/115 in produzione con il punto 4 (letture insieme, in slot vicini) e un controllo sui termini contati male: server fbc05ef481af (Daylex e774b99), banco 17/17; rfc/113, 114 e 115 archiviate

Obiettivo: costruire il punto 4 di rfc/115, chiudere le RFC, stabilizzare fino a LTS, poi commit e rilascio.
Costruito: lo strumento `leggi_insieme` (2 o 3 letture che non dipendono l'una dall'altra); il conduttore le lancia
insieme con `scheduler.merged`, ciascuna in una corsia (`Plan.lane`, `runstate.place`), e nomina gli esiti «Compito N».
Misurando i token al secondo è emerso che due compiti insieme scrivevano a 29-37 tok/s ciascuno: llama-server
(`--no-kv-unified`) decodifica in un solo batch solo slot con numeri consecutivi. `Scheduler.row` chiede a `/slots`
quali slot generano (`LlmClient.processing`), mette da parte una fila libera per le corsie di una chiamata e vi
piazza le loro generazioni: ora 54-58 tok/s ciascuna.
Il banco (ora 17 turni) ha trovato un difetto vero: una frase che contava un termine da una data del caso a un
giorno che nessuna fonte dà («scadeva 60 giorni dopo, il 11/04/2026») non era letta, perché la sua origine era
sconosciuta, e la risposta dava per tempestivo un decreto notificato in ritardo. Ora `terms.counted_ends` e
`provenance.validate_claims` la trattano come affermazione sul caso e il rifiuto dà il giorno del calendario.
Costruiti anche i punti aperti dell'RFC: termini all'indietro e in mesi nel blocco dei giorni, pagine corte
impacchettate, una riga sulla lunghezza per le ricette in prosa.
Verifica: `python check.py --host trainer` sull'albero 61b29898bf04: 1922 passati, 19 saltati, moduli 392, exit 0.
Banco full18 con la produzione ferma: candidato 17/17 in 376,6 s, base (7c5a41d) 15/17 in 377,9 s; i quattro turni
con più letture 78,5 s contro 83,7 s. Il banco full17 era inquinato (un utente provava l'app: 35 tok/s ovunque).
L'albero in stage differiva da quello controllato solo per il bit eseguibile di deploy/backup.sh.
Rilascio: commit e774b99; produzione ferma dalle 19:09 con l'OK dell'owner; `rollout-api.sh` alle 19:31, health ok
con source fbc05ef481af; `conductor.probe` ok; `release_check --host trainer --hold released` tutto ok (source,
venvs, units, files, hold, console); OCR ripartito con l'API; cartella /tmp rimossa.
Ritorno: /opt/daylex/api-backups/daylex_server.20261212T183124Z (server ebb085f5905a).
Chiusura: rfc/113, rfc/114 e rfc/115 archiviate in archive/rfc-0016; cinque lezioni aggiunte.
Aperto: il tempo di un turno resta −28% rispetto a prima dell'RFC, non −40% (lo decidono i giri di Claude e il
compito più lungo); due utenti insieme cadono ancora in slot a caso: serve una RFC per mettere ogni generazione in
fila senza perdere il prompt in cache di una corsa lunga. Nessuna prova fatta nell'app reale dopo il rilascio.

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
