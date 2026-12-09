# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (158 lines, ~4304 tokens) to archive/session-0034.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0034.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 3 from archive/session-0034.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-12-09T10:45 -->
## 2026-12-09T10:45 — rfc/064 punto 4: la configurazione 4 × 65536 installata, misurata e provata nel ritorno a novembre; sei difetti di deploy corretti; il rilascio aspetta la libreria legale (10dcd0e, cc2cd32, 19285fe)

Obiettivo: il punto 4 della lista, cioè rfc/064 sullo stato vero, il deploy di B, il riavvio, la prova del ritorno e run_evals, nella configurazione 4 × 65536 q4_0 approvata dall'utente.
Sull'host, con la sospensione tolta solo per la finestra («nessuno passa»: manutenzione senza esenzioni):
- pulizia delle unità una tantum e riavvio su 7.0.0-48;
- `snapshot.sh save novembre`, poi tre rebuild.
I rebuild hanno trovato sei difetti, ciascuno corretto con il suo test e il check verde sul trainer:
- 74732f8: `nvml.h` e `LEAN_HARNESS=on`; senza, sarebbe partito il server completo;
- 10dcd0e: install.sh accetta un bias ricostruito da solo; il difetto c'era dall'inizio e fermava ogni rilascio;
- cc2cd32: il release check legge il pin per URL di Paddle; install.sh rifà con uv il venv dell'API, che si teneva pip;
- 19285fe: worker OCR a 4 GB, dopo un picco misurato di 2,65 GB su 3.
Misure:
- VRAM 12,99 GB a riposo, 13,43 GB al massimo;
- fascicolo_e2e con 2 conversazioni scansionate: 24/42; l'atto fallisce sempre perché senza app nessun editor conferma;
- run_evals sull'API isolata, libreria di novembre, dense/rrf: 24 e 22 contro 24 del candidato a 4 × 32768. Stessi fallimenti sistematici (crea_diffida, relazione_anonimizza), nessuna perdita misurabile.
Ritorno: `save dicembre`, poi `restore novembre` (health 5d72f152bf6e, release_check lo rivede), poi `restore dicembre` (health identica).
Chiusura:
- sospensione rimessa e `daylex off`;
- riga di manutenzione rimessa identica, verificata per hash; la copia salvata è stata rimossa;
- grammar e retrieval spente come l'08-12, GPU libera, /tmp del trainer pulita;
- release_check held: ok tranne grammar e retrieval, spente come prima.
Scoperta che blocca il rilascio: la libreria legale di novembre ha 34 giorni e install.sh ne accetta 30. `-FreshLegal` ne costruisce una più povera:
- 111 atti contro 127, mancano 16 atti tra cui GDPR, AI Act, NIS2, TUIR, TUB, TUF, D.Lgs. 81/2008;
- nessuna versione temporale e nessun release_id, quindi niente ricerca dense.
È installata dietro la sospensione; la decisione è dell'utente (rfc/064 §4.1).
Effetti collaterali da riferire:
- il riavvio ha svuotato /tmp/daylex-neg-yCSum2 e /tmp/daylex-qseries-code;
- il file della sospensione è stato ricreato con un'ora nuova;
- l'autoremove ha tolto libnss3-tools;
- la voce è stata riscaricata (3,1 GB).
rfc/064 riscritta con esiti e decisioni aperte.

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
