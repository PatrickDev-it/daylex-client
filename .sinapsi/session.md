# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (158 lines, ~4304 tokens) to archive/session-0034.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0034.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 2 from archive/session-0034.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-09T12:07 -->
## 2026-12-09T12:07 — rfc/064 punto 3: libreria legale di dicembre 41df681d dalla pipeline, misurata pari a novembre e installata dietro la sospensione; decisioni dell'utente e regola di AGENTS.md (e202574, bb1c0bd, f0db673)

Obiettivo: punto 3 della lista, le decisioni dell'utente di rfc/064 §4.
Decisioni:
- libreria (a), una generazione nuova;
- pianificatore con l'abbonamento personale, solo il titolare (MVP);
- schema dei metadati sostituito dalla regola «chi vede cosa» in AGENTS.md (bb1c0bd);
- voce Gemma spenta;
- informativa e dossier lasciati cadere dall'utente.
AGENTS.md ha anche «Project phase»: sviluppo iniziale, solo prestazioni e affidabilità, testi brevi.
Libreria:
- catena di novembre rifatta sul trainer in /tmp, su fonti del 09-12;
- piano storico corretto con i 188 job di 90ee56df più i 23 di t03;
- e202574: build.py richiede due volte, dopo una pausa, gli articoli che Normattiva non dà, così le lacune passano da 5-8 a 0;
- generazione 41df681d: 127 atti, 21.423 articoli, 5.126 pronunce, 0 lacune, 210 versioni temporali;
- bias identico all'installato, indice di 43.151 chunk.
Confronto con novembre sul trainer, due retrieval_runtime temporanei:
- hybrid_benchmark sui 132 casi gold: dense e rrf identici; rerank r@8 0,735 → 0,727 (stat-4 dal 7° al 9° posto), MRR 0,513 → 0,518;
- temporal_benchmark 1200/1200 per entrambe le librerie.
f0db673: RETRIEVAL_INDEX = 41df681d; test_config controlla la forma del percorso, non il digest. `check.py --host trainer` verde.
Installazione dietro la sospensione, con api, llm e retrieval ferme:
- stato in /opt/daylex/ingestion/t04-20261209 e `pipeline publish` (la libreria precedente nel suo published/);
- lang_bias, indice e /etc/daylex/common.env installati dal repo, dopo aver verificato che l'hash del vecchio coincidesse;
- legal.verify ok.
release_check --hold held: venv e hold ok. Il sorgente differisce solo per build.py; grammar e retrieval sono disabilitate come prima.
Ho tolto l'unità fallita daylex-legal-cmp e la cartella /tmp; nessun processo rimasto.
Aperto: rilascio (§3) con l'OK dell'utente.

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
