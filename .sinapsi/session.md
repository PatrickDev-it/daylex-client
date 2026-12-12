# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (173 lines, ~4438 tokens) to archive/session-0036.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0036.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0036.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-10T12:38 -->
## 2026-12-10T12:38 — rfc/114 in produzione con l'OK dell'owner: server ebb085f5905a con agent_providers 0.6.0 e client v0.1.0-b5201 (dopo la correzione di un test instabile su macOS)

Obiettivo: con l'OK dell'owner, il deploy del server insieme al modulo agent_providers 0.6.0, poi la release del client di rfc/114.
Server:
- release_check prima: solo le differenze attese (source, agent-providers 0.5.0).
- Pacchetto `git archive HEAD:src/server` + `vendorable.py export .`, con SHA256SUMS, in /tmp/daylex-deploy-rfc114.* sull'host; somme verificate.
- activeRuns 0. Modulo prima del codice, perché è retrocompatibile (on_text è opzionale):
  - vecchia cartella in /opt/daylex/api-backups/modules.agent_providers.20261210T113410Z, nuova copiata;
  - `uv pip install --no-deps` nel venv API, `uv pip check` ok, versione 0.6.0 con on_text.
- rollout-api.sh ok (backup daylex_server.20261210T113420Z), health source ebb085f5905a.
- Probe del conduttore ok: turno vero di 1,8 s, worker terminato pulito.
- release_check dopo: tutto ok. Cartella /tmp rimossa.
- Errore mio: un primo comando leggeva /etc/daylex/common.env e il classificatore lo ha bloccato. La porta ora si prende da deploy/common.env del repo.
Client:
- PR #9 (43dd7ae) verde; fast-forward di main. PWA pubblicata, ma il desktop si è fermato su macOS.
- Causa: export_origin_test cerca l'assenza di «KB» e la cartella temporanea casuale era daylex-exportRKBT2G. Il test ora cerca `\d KB`.
- Daylex 3af1ef4, PR #10 verde, fast-forward a f19fb2c: release v0.1.0-b5201 Latest, desktop e PWA verdi.
Lezioni aggiunte: test di assenza e installazione di un modulo prima del rollout.
Aperto: prova nell'app reale e rfc/115.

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
