# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (158 lines, ~4304 tokens) to archive/session-0034.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0034.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0034.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-09T12:32 -->
## 2026-12-09T12:32 — rfc/064 rilasciata: sospensione tolta, Daylex acceso con libreria e indice 41df681d, sorgente a HEAD, snapshot dicembre-rilascio; release check ora confronta unità e drop-in con deploy/ (379ea74)

Obiettivo: il rilascio di rfc/064 §3, con l'OK dell'utente ai passi 1, 3, 4 e 5.
Il passo 2 è stato corretto dall'utente: il pianificatore resta `all-authenticated`, con l'abbonamento del titolare per ogni account di prova (un dispositivo ciascuno, su più PC, per emulare la produzione). Scritto in AGENTS.md.
Il rilascio (release.sh e release2.sh in /tmp, eseguiti come unità transitorie):
- sospensione tolta; grammar e retrieval abilitate e accese;
- la retrieval serviva ancora 2942c80d: l'unità messa a mano a novembre fissava l'indice in due drop-in (40-rfc034, 41-rfc035). Sostituita da quella di deploy/; le vecchie sono in /srv/daylex/retired/retrieval-unit-20261209. Ora serve 41df681d;
- `daylex on`: priority ha messo in pausa il worker GPU della coda TTS, come prevede priority.env;
- rollout-api.sh a HEAD: health source 0d26dfffee29, planner claude, manutenzione attiva; dense e rrf non degradate;
- snapshot.sh save dicembre-rilascio;
- api e llm riportati a disabled, come vuole la composizione: dopo un riavvio dell'host si lancia `daylex on`.
379ea74, il release check legge due cose nuove:
- `files`: le unità e i drop-in di /etc/systemd/system confrontati byte per byte con deploy/;
- le unità tenute spente dalla loro condizione (la voce) non sono deriva.
I due drop-in dell'API fatti a mano (80-admin, 95-owner-planner) ora sono in deploy/.
Verifica:
- check.py --host trainer verde: server 1879, doc_extract 392, tripwire 0;
- release_check --hold released: source, venvs, units, files e hold tutti ok.
/tmp ripulito, nessuna unità transitoria rimasta.
Aperto: aprire agli altri utenti, cioè chiudere la manutenzione, solo con un OK a parte.

<!-- sinapsi:entry 2026-12-09T13:25 -->
## 2026-12-09T13:25 — Prova su Mac del 09-12: cinque cause trovate e corrette (risposta nascosta, export con nulla aperto, modifiche ripetute, domande scritte nel documento, richieste di mostrare lette come modifiche); 7/7 domande ora in chat (1486c9c, ff72db8, fc03d6b)

Obiettivo: capire perché le nuove API erano inutilizzabili nella prova dell'utente su Mac (09-12, circa 12:40) e perché le
domande in chat finivano scritte nella memoria invece che nella risposta.
Cause, riprodotte sull'API di prova isolata (porta 8795, /tmp/daylex-debug-20261209) e corrette:
1. Risposta nascosta: con il pianificatore la risposta del 9B finiva in una scheda MATRIX chiusa con «Apri la scheda
   privata». Client (ff72db8): la scheda dei risultati si mostra aperta come «Risposta» con AgentMarkdown; costanti
   findingsTitle/findingsSection generate da gen_dart; ricevute riformulate in public_task.
2. Lettura o export con nessun documento aperto: undici formati provati fino al limite di passi. Nuovo cancello
   NOTHING_OPEN (tools.READS_OPEN), seguito da risposta immediata in chat; ora viene PRIMA di READ_ONLY (fc03d6b).
3. Modifica che reinvia blocchi invariati fino al limite di passi: in modalità ibrida l'inattività chiude la corsa.
4. Domande dopo una conversazione di redazione: l'intake si portava dietro gli ordini precedenti (revise/draft) e
   read_only riconosceva solo le domande che iniziano con una parola interrogativa. Nuova matter_question in
   workflow.py: una domanda è un ordine solo con un verbo di lavoro rivolto all'assistente (_WORK_ASKED, qualsiasi forma,
   entro 3 parole) o alla 2ª persona / 1ª plurale (_YOU_WORK); _EDIT_VERB non scatta su applicabile, cancellazione,
   firmatario o salvaguardia.
5. «Ok, mi apri nel pannello laterale la scheda privata» veniva trattato come modifica: _SHOW (mi apri, mostrami, fammi
   vedere, ma non «un/una/nuovo») lo legge come richiesta di lettura, salvo che chieda anche lavoro.
Verifica:
- `python check.py --host trainer` verde: server 1913, doc_extract 392, ruff, gen_dart, tripwire;
- flutter test locale (BelowNormal): refactor_app_ui 10/10;
- sonda reale questions2.py (dopo «Prepara una memoria» / «Aggiungi un paragrafo»): prima 5/7 scritture, ora 0/7
  scritture e 0/7 documenti creati, 7/7 concluse; pianificatore claude su tutte, circa 2 s, nessun ripiego.
Aperto:
- le mie prove sull'API di prova si sono sovrapposte alla prova dell'utente tra le 12:40 e le 12:47;
- «La penale prevista nel contratto è manifestamente eccessiva?» una volta ha fallito due volte la riparazione di
  reply_provenance, chiudendosi in errore; non ancora indagato.
Il deploy del server e la release del client aspettano l'OK. La regola 7 (variabili renderizzate dall'app) richiede
prima una RFC.

<!-- sinapsi:entry 2026-12-09T15:03 -->
## 2026-12-09T15:03 — Rilasciati con l'OK dell'utente: server 33108f4f9300 in produzione (domande in chat, nulla aperto, modifiche ripetute) e client v0.1.0-b3702 (risposta aperta sotto «Risposta»); CI del client riparata (pnpm, pacchetti, test web)

Obiettivo: portare agli utenti le correzioni della prova su Mac, con l'OK dell'utente («ti do il mio OK per tutto»: deploy del
server e release del client; la manutenzione resta attiva, chiuderla richiede un OK a parte).
Server (14:36 ora italiana):
- `git archive HEAD:src/server daylex_server` caricato in modo atomico, poi `sudo -n bash rollout-api.sh`, con 0 corse attive;
- /health: source 33108f4f9300 (lo stesso verificato sull'API di prova), plannerProvider claude, manutenzione attiva;
- `release_check --hold released`: source, venvs, units, files e hold ok;
- backup in /opt/daylex/api-backups/daylex_server.20261209T133627Z;
- rimosse /tmp/daylex-debug-20261209 e /tmp/daylex-release-20261209b; l'unità di prova era già ferma.
Client: commit-tree di src/client sopra daylex-client main 4753719, PR 5 per la qualifica, poi fast-forward di main ad aafb69e.
Oltre a ff72db8 la release porta tre commit di Daylex mai pubblicati: 43de051, 4e84583 e 11b57dc.
La qualifica ha trovato tre guasti, corretti:
- web.yml usava `npm ci` senza package-lock.json → corepack + `pnpm install --frozen-lockfile` (1814d2c);
- web.yml faceva pub get solo in app/, mentre analyze.py ora analizza anche packages/ → pub get per ogni cartella, come
  release.yml (ad6ce9b);
- test web delle impostazioni: Stack Overflow nel caricatore di DDC, che collega la libreria delle icone in fondo al
  build. Riprodotto in locale (test-web.py, Chrome, BelowNormal); con LucideIcons letto prima del build i test passano
  6/6. Il fix è un `setUpAll` che legge le icone prima (d7c9545). La build di release (dart2js) non ha questo caricatore.
Pubblicazione:
- lo scenario «valid» dell'updater Windows è fallito due volte («The update window did not load») sull'immagine del
  runner 20261207, mentre passa sulla 20261129 (PR, e terzo tentativo). Il codice dell'updater è invariato rispetto a
  4753719;
- al terzo tentativo publish ok: GitHub Release v0.1.0-b3702 alle 15:02 UTC (DMG e ZIP macOS, setup e ZIP Windows,
  Linux, manifest); PWA pubblicata.
Note della versione riscritte: 3 righe.
