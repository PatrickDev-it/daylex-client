# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (158 lines, ~4304 tokens) to archive/session-0034.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0034.md is the LATEST and the only one usually worth opening. -->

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

<!-- sinapsi:entry 2026-12-09T18:15 -->
## 2026-12-09T18:15 — Updater Windows riparato sull'immagine runner 20261207: finestra senza JSON (1-3 s), installer che risponde subito, attese 30/10 s; PR daylex-client #6 verde, merge = release in attesa di OK (7aae513)

Obiettivo: «risolvi il problema del windows builder». Sull'immagine windows-2025-vs2026 20261207 il controllo updater falliva in due modi.
- «The update window did not load»: la finestra di aggiornamento superava i 4 s di attesa dell'app.
- Una volta «Updater did not acknowledge startup»: l'installer non rispondeva entro 10 s, e l'aggiornamento non partiva.

Diagnosi: oltre 60 esecuzioni dispatch di updater-check.yml con marcatori di tempo per fase, su un ramo di debug ora cancellato.
- Nella finestra, `ConvertFrom-Json` carica il modulo Utility di PowerShell: 0,7-1,9 s sull'immagine vecchia, ~4 s sulla nuova. WinForms costa solo 0,1-0,3 s.
- Nell'installer, `Get-Date` dentro `Note` caricava lo stesso modulo prima del segnale di pronto. Il solo avvio a freddo di PowerShell vale 1,7-3,9 s.
- Provato l'avvio della finestra in parallelo all'installer: i due PowerShell a freddo si rallentano a vicenda (3-14 s). Scartato, con un commento nel codice.

Correzione (installer.dart, test-windows-updater.ps1):
- la finestra legge i testi da splash.txt separato da NUL: pronta in 1-3 s, prima 1,4-9,5 s;
- l'installer scrive `ready` prima della prima nota, e `Note` usa `[DateTime]::Now`;
- `_installerWait` 30 s e `_splashWait` 10 s, con un solo helper `_appears`;
- il test fallisce anche se l'app ha rinunciato alla finestra (nota in install.log) e stampa install.log.

Verifiche:
- analyze locale pulito (BelowNormal);
- `python check.py --host trainer` exit 0: server 1913, moduli 392, tripwire 0;
- sul commit finale: 12/12 e 8/8 controlli updater, di cui 2 sulla 20261207; le 4/4 precedenti sulla 20261207 avevano la stessa logica;
- PR #6 (a665d16, un solo commit con albero = HEAD:src/client) tutta verde. La build Mac è passata al secondo tentativo dopo due «job not acquired» per capacità di GitHub.

Aperto: il merge di #6 su main del client è una release e aspetta l'OK dell'utente.

<!-- sinapsi:entry 2026-12-09T20:54 -->
## 2026-12-09T20:54 — Rilasciato con l'OK dell'utente il client v0.1.0-b4402 (Latest): updater Windows riparato per macchine lente e immagine runner 20261207; main di daylex-client a 5fd2404 (Daylex 30a6fe4)

Obiettivo: pubblicare la riparazione dell'updater Windows (7aae513) con l'OK dell'utente («ti do il mio OK»).
Cosa è cambiato:
- src/client/release-notes.md riscritto: una sola riga per l'utente (aggiornamenti affidabili su Windows anche sui
  computer lenti, con la finestra «Aggiornamento in corso» visibile). Validato con scripts/release_notes.py read().
- Daylex 30a6fe4 (note). Il commit di PR 5fd2404 su main aafb69e ha l'albero di HEAD:src/client (47d99582…, verificato).
- PR #6 (fix-updater-window) è verde su 5fd2404: linux, windows, updater, web. La build macOS è stata rilanciata una
  volta per «job not acquired».
- main di daylex-client: fast-forward aafb69e → 5fd2404 (PR #6 risulta MERGED).
  - Build and publish PWA run 51 e Build and publish desktop run 43: success al primo tentativo.
Verifica:
- `python check.py --host trainer` exit 0 prima del commit delle note: server 1913, moduli, tripwire 0.
- `gh release list`: v0.1.0-b4402 Latest, 20:53 UTC. Asset: dmg, zip mac/linux/windows, Setup exe, sha256,
  linux/macos/windows.json.
- windows.json firmato: build 4402, note corrette.
Nota: l'aggiornamento b3702 → b4402 usa ancora l'installer di b3702, quindi la riparazione vale dagli aggiornamenti
successivi a b4402. Su una macchina lenta questo passaggio può ancora rinunciare alla finestra (l'app resta sulla sua
schermata) o, nel caso peggiore, all'aggiornamento: si riprova al riavvio.
Aperto: invariato (reply_provenance, audit visivo, RFC regola 7, rfc/064 Consequences, chiusura della manutenzione).

<!-- sinapsi:entry 2026-12-09T22:52 -->
## 2026-12-09T22:52 — Audit in sola lettura della comunicazione Claude↔9B e della chiarezza degli strumenti: in ibrido si perdono gli esiti testuali del server e gli hook lavorano su una chat nascosta; leve in ordine

Obiettivo: su richiesta dell'utente, riscansione riga per riga della comunicazione tra Claude (pianificatore Opus) e il 9B
e della chiarezza degli strumenti, con considerazioni non ordinarie. Sola lettura: nessuna modifica al codice, nessun commit.
Letti per intero: public_task, planner_worker, orchestration, bounded_planner (__init__, reporting), agent_providers
(claude_code, __init__), scope, intents, receipts, admission, runstate, runs, tools, context, scheduler, kit/llm, dispatch,
gates, hooks, pipeline; deploy/api.env. Sinapsi: get_neighbors su follow_up e prepare_work, get_node su planner_holder e
verified_source_links, query_graph (FRESHNESS unknown, quindi i file letti come autorità).
Trovati dalla lettura (non riprodotti con un test):
1. In ibrido `_shown` scarta ogni protocol.text: si perdono critique_report, support.report e il riepilogo dell'ispezione.
   Receipt non ha fatti per loro. Un turno di critica con punti aperti chiude con «modifiche confermate». Nessun test di
   critique_report sotto il pianificatore.
2. In ibrido, nelle corse di modifica o di nuovo documento, i 12 hook e amend girano sulla chat del 9B, che è nascosta.
   Una provenienza esaurita porta a PARTIAL/STUCK e il report dice «incompleta» anche con modifiche riuscite. Potrebbe
   spiegare il ripiego di reply_provenance già aperto. Il SYSTEM_PROMPT chiede ancora un riepilogo di 1-3 frasi.
3. findings_card usa state.reply grezzo e salta verified_source_links: link alle fonti non validati nella scheda privata.
4. Tre insiemi diversi di «goal di lettura»: receipts.py:78, runs.py:709, pipeline.py:144.
5. Latenza: il timeout del provider non è LASTING, quindi i tentativi sono 2 (circa 80 s) prima del lavoro, più fino a
   45 s di report. Ogni chiamata avvia un processo nuovo dell'Agent SDK.
Chiarezza degli strumenti:
- nomi e parametri misti, oggetti di stile senza proprietà, nessuno strumento per chiedere o per chiudere, rifiuti in prosa;
- Claude riceve codici di azione senza descrizione;
- il LoRA è legato allo schema attuale, quindi un cambio di nomi va misurato.
Receipt.QUESTION nasce solo da due domande scritte dal server (quote_attachment, la nota dei campi), mai dal 9B.
Considerazione centrale: Claude sta a valle del classificatore più debole (IntentGate più le regex). Proposta invertita:
Claude capisce la richiesta e restituisce i campi chiusi del Plan, una tabella ordina le azioni, il 9B esegue.
Verifica: nessun comando di test (audit). Ogni affermazione ha un file:riga letto.
Aperto: riprodurre i punti 1 e 2 su un'API di prova prima di correggerli.

<!-- sinapsi:entry 2026-12-10T00:45 -->
## 2026-12-10T00:45 — rfc/113 costruita: Claude orchestra con strumenti e variabili, il 9B riceve solo compiti, l'app mostra i valori e esegue le azioni; verde sul trainer, nulla committato né rilasciato

Obiettivo: la richiesta del 10-12 («risolvi tutte queste cose di comunicazione»): il 9B non riceve mai il messaggio
dell'avvocato, Claude lo capisce, dà compiti singoli e parla come unico assistente; RFC 113 ACCEPTED.
Server (src/server):
- agent/catalog.py (strumenti di Claude, SYSTEM_PROMPT, brief, Task READ/WRITE/EDIT), conductor.py (socket col
  worker, compiti al 9B, azioni nell'app, rilettura del documento, probe), variables.py (forma in protocol.VARIABLE);
- runs.prepare in modalità compito: niente IntentGate, il tipo decide; gate READ_ONLY rifiuta le scritture di un
  compito «leggi»; regola idle per i compiti;
- protocollo 2: evento `variables`, findings tolti, Turn.card (le schede vanno al 9B unite alla risposta con
  context.joined_cards, il conduttore le scarta: Claude non le vede mai);
- tolti orchestration.py, receipts.py, test_cloud_planning, due evals, bounded_planner dalla composizione;
  agent_providers 0.5.0 nel lock; planner_worker ripulito (ruff); gen_dart emette anche le aree di `mostra`.
- test nuovi: test_conductor.py (criterio di rilascio sul testo inviato al 9B, schede, variabili, rifiuti, azioni,
  errore di servizio, worker), test_tasks.py (comportamenti dei compiti), joined_cards in test_stable_prefix.
Client (src/client/app):
- AgentTurn.card; evento variables → SessionState.values, salvati con la chat; `{NOME}` sostituito alla vista e
  nella copia (withValues), il testo resta come scritto;
- azioni nuovo_documento / mostra / apri_browser / vai_a_pagina: domain/assistant_actions.dart, host
  ThreadToolHost, ToolRunner; etichette it/en; scheda findings tolta.
Verifica:
- `python check.py --host trainer`: server 1848 passati 19 saltati, moduli 392, ruff ok, gen_dart current,
  tripwire 0;
- Flutter locale BelowNormal: analyze pulito; suite 687 passati, 1 fallito per ambiente (server_trust_test
  vuole openssl, assente su questo PC).
Aperto: commit (attende la richiesta), release coordinata server+client (protocollo 2), prova nell'app reale.
