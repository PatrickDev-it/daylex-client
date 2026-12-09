# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (183 lines, ~4146 tokens) to archive/session-0033.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0033.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-08T21:12 -->
## 2026-12-08T21:12 — rfc/074 misurato: l'OCR su GPU accanto al 9B sta in memoria e legge 53 file/min con il layout su GPU, ma il cancello di contesa non passa; decisione aperta (40b8152)

Punto 1 della lista data all'utente: le misure di rfc/074 e la configurazione migliore per la nuova produzione.

Come è stato misurato
- Sul trainer, con GPU libera e produzione sospesa.
- Ogni servizio in un'unità transitoria daylex-perf-* (uid trainer, nice 19), con i limiti delle unità di produzione.
- Tutto nella cartella /tmp/daylex-perf-074, poi rimossa.
- Script e risultati in src/reports/docs/gpu-ocr-9b-2026-12-08 (README, script/, results/).

Risultati
- VRAM: il picco con 9B 4×32768 + LoRA, OCR a 2 slot e layout su GPU è 11,74 GB su 16,31.
- OCR da solo su hard1:
  - 6,2 file/min con i limiti di oggi;
  - 19,1 file/min con 8 CPU e PADDLE_PDX_CPU_NUM_THREADS=4;
  - 53 file/min con il layout su GPU (paddlepaddle-gpu 3.3.1 cu130), anche con i limiti CPU di oggi.
- Il profilo py-spy mostra che il 91% del tempo del worker è inferenza di PP-DocLayoutV4 su CPU.
- `OMP_NUM_THREADS` non conta; i thread di Paddle li decide `PADDLE_PDX_CPU_NUM_THREADS`.
- Contesa, primo token p95 del 9B:
  - con 4 utenti: +24% con il layout su CPU, +50-65% con il layout su GPU, con 1 o 2 slot;
  - con 1 utente: +53%, decode da 58 a 35 token/s.
  - Il cancello del 15% non passa con nessuna configurazione con l'OCR sulla GPU: due processi si dividono la scheda
    a turni.
  - Il costo totale per il 9B è uguale con il layout su CPU o su GPU; su GPU dura meno.
- Fedeltà invariata: hard1 McNemar p ≥ 0,69 in ogni prova; set4 su GPU 0 e 0 chiavi diverse su 4060.
- Leve del 9B:
  - cache-ram 8192 porta le conversazioni di 3 turni da 41 a 72 token/s;
  - ubatch 1024 peggiora;
  - la LoRA a runtime costa il 20% del decode.

Codice
- evals.fidelity legge da un worker in esecuzione (--socket) con il lettore di layout che nomina ocr.env; c'è un test
  nuovo.
- ocr.env ora ha OCR_PYTHON=3.13.16: uv 0.13.1 non installa 3.13.18, quindi l'install sarebbe fallito.

Verifica e commit
- `python check.py --host trainer`, primo giro rosso: il test nuovo importava page_ocr nella venv dell'API.
- Corretto con lo stub in sys.modules; secondo giro verde: server 1857, moduli 392.
- Commit 40b8152.

Documenti e pulizia
- rfc/074 riscritto: MEASURED, decisione aperta tra A (OCR su CPU), B (condivisione, raccomandata) e C (precedenza
  al 9B, RFC da scrivere).
- Host pulito: nessuna unità perf, GPU a 2 MiB. Rimosso il worktree vuoto rimasto.
- Lezione: mai scrivere script shell con Python write_text su Windows (CRLF); le code c, d ed e sono fallite per
  questo e sono state ripetute.

<!-- sinapsi:entry 2026-12-09T02:06 -->
## 2026-12-09T02:06 — rfc/064 §1: il contesto utile del 9B per un utente è 64k token; KV q4_0 gratuita fino a 64k, LoRA peggiore oltre 8k, il ragionamento giusto 44/46 quando finisce (9105f4d)

Obiettivo: punto 2 della lista (rfc/064 §1), riorientato dall'utente sul contesto massimo del 9B per un solo utente; i 20 utenti messi in secondo piano.
Decisione dell'utente su rfc/074: B (OCR e layout sulla GPU condivisa). Metrica: tempo di conclusione della richiesta a parità di accuratezza; meglio più lento ma più accurato.
Nuovo banco evals.long_context: fascicoli sintetici da 8k a 250k token, 10 domande per file (5 importi per protocollo a 5 profondità, 2 date per tipo+parte, 2 richiami a due salti, 1 conteggio). Sottocomando origin per l'origine dei valori sbagliati. evals.stats.mcnemar_p, condiviso con evals.fidelity.
Prove sul trainer (unità daylex-ctx-llm, 1 slot × 262144, llama 15fcfc7): v1-q4, v1-q8, v1-f16, base-q4, v1-q4 con ragionamento (2 file, tetto 4096).
- v1-q4: importi 25/22/22/19/19/11 su 25; date, richiami e conteggi crollano oltre 8k; prefill 3 s a 8k, 28 s a 64k, 68 s a 128k, 178 s a 250k.
- KV: q4_0 uguale a f16 domanda per domanda fino a 64k. Da 128k f16 +6/−0 (p=0,031), q8 +6/−1 (p=0,12).
- VRAM a 262k: q4 8,94 GB, q8 10,99, f16 13,84. Con l'OCR (4,55): q4 sta (13,5), q8 sotto il margine di 1 GB.
- LoRA: il base ne indovina 16 contro 4 (p=0,012), meglio da 32k in su, e più veloce. A 8k v1 avanti.
- Ragionamento: giusto 44/46 quando finisce, contro 35 senza sulle stesse domande. Da 64k metà dei ragionamenti supera 4096 token e resta senza risposta. 28 s a risposta a 8k, 1,5-2,5 min oltre.
- Origine degli errori: su ~130 valori sbagliati per prova, 2-4 inventati (tutti ≥64k). Gli altri sono valori veri di un altro documento o del primo salto. validate_claims non li ferma.
Altri punti di §1:
- testi mail: nessun set di valutazione con mail, niente da aggiornare;
- per famiglia: v-9b-lean32 contro r30-9b +13/−12, p=1, nessuna famiglia persa;
- scenari realistici registrati: 9B 24/30 in 17 min, Inkling 29/30 e 28/30 in 44-49 min;
- uso reale: 13.400 token per passo in mediana, massimo 29.600, contro un tetto di 28.672.
Verifica: python check.py --host trainer verde due volte (server 1861 poi 1862 con origin, doc_extract 392, ruff, tripwire 0). Commit 9105f4d per percorso. Host pulito: /tmp/daylex-ctx-064 rimosso, nessuna unità daylex-ctx, GPU 2 MiB.
Aperto: scenari realistici con la configurazione nuova (si fanno nella prova del punto 4); memoria .sinapsi non ancora committata (rfc/074 ACCEPTED B, archivi).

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
