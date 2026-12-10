# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (170 lines, ~4540 tokens) to archive/session-0035.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0035.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 2 from archive/session-0035.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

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

<!-- sinapsi:entry 2026-12-10T01:24 -->
## 2026-12-10T01:24 — rfc/113 in produzione: commit, release del client v0.1.0-b4601 e deploy del server f8976557f123

Obiettivo: commit, release e deploy di rfc/113 (OK esplicito dell'utente: «si fai commit, release e deploy»).
Commit su Daylex master, per percorso:
- 5e88e7c server (+ README, modules/README, lock.json);
- 44fd1e2 client;
- 783d192 note di rilascio (3 righe, validate con release_notes.read()).
Release del client:
- commit-tree di HEAD:src/client sopra il main di daylex-client 5fd2404 (stesso albero di 30a6fe4) → 03112ae;
- PR #7 con CI verde (Linux, macOS, Windows, updater, web), poi fast-forward di main;
- «Build and publish desktop» e PWA riusciti; `gh release list` dà v0.1.0-b4601 Latest.
Deploy del server sul trainer, script in /tmp/daylex-deploy-rfc113 con SHA256SUMS, poi rimosso:
1. agent_providers 0.5.0 dall'export `vendorable.py export` (rsync in /opt/daylex/modules, `uv pip install --no-deps`);
   la 0.5.0 aggiunge soltanto, quindi resta compatibile all'indietro;
2. daylex-planner@.service (RuntimeMaxSec 1205) con daemon-reload, e personal-planner.sh;
3. rollout-api.sh: backup /opt/daylex/api-backups/daylex_server.20261210T012247Z;
4. probe del conductor riuscito (turno sintetico con Claude); `daylex-personal-planner status` dà claude;
5. tolto bounded-planner dal venv e da /opt/daylex/modules.
Il primo `uv pip check` è fallito: la distribuzione daylex-server richiedeva ancora bounded-planner.
- Causa: rollout-api.sh cambia solo il codice, non /opt/daylex/api/pyproject.toml.
- Correzione: installato il pyproject di HEAD e `uv pip install --no-deps /opt/daylex/api`. Annotato in lessons.
Verifica:
- `release_check.py --host trainer --hold released`: ok su source, venvs, units, files e hold;
- /health: ok, source f8976557f123, plannerProvider claude, activeRuns 0;
- api, planner.socket e llm attivi.
Aperto:
- provare le azioni nell'app reale con b4601;
- decidere della ripetizione a coppia;
- cifrare i valori nell'app;
- portare in streaming la risposta finale di Claude.
