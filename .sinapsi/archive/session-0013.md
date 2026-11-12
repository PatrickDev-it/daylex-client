# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (146 lines, ~4424 tokens) to archive/session-0012.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0012.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-05T17:53 -->
## 2026-11-05T17:53 — Valutata architettura esempi dinamici e revisione: adatta se selettiva; individuato divario tra fonti recuperate e campione del critico

Richiesta: verificare aderenza della proposta few-shot dinamico e critic loop alle capacità del dedicato.
Consultati Sinapsi, codice effettivo, prove RFC034 e fonti primarie; nessun accesso SSH o nuovo calcolo modello.
Liu/ACL sostiene selezione esempi in compiti NLP,non garanzie giuridiche;Reflexion distingue memoria episodica.
CRITIC e Huang chiariscono ruolo del feedback esterno e rischio di autocorrezione senza prove.
Respinte promesse zero allucinazioni,latenza zero,temperatura0=logica e30–60secondi universali.
Guide selettive già inplaybooks,controlli inhooks,richiesta immutabile inrepair,capacità inscheduler/admission.
Individuata discrepanza statica:planner aggiorna state.consulted,semantic_audit.sample usa fonti iniziali plan.sources.
read_in_sources include già le consultazioni:proposta di riuso e campionamento peraffermazione,non duplicazione.
La discrepanza non è stata attribuita causalmente ai risultati semantici senza riproduzione dinamica.
Q3file10,93GB nonVRAM;FlashAttention eKVq4 già configurati,32kuno slot già collaudato.
RAM128GB non elimina calcoloGPU o code;corpus5099pronunce non prova vent'anni diCassazione.
Proposti0–2esempi600–1200token per sezione,isolamento per spazio di lavoro e permessi e nessuna promozione degli esempi a fonti.
Critico probabilistico mirato,una correzionelocale,seconda solo con errore verificabile;invarianti obbligatori conservati.
Nessuna nuova orchestrazione o DB necessari per principio;stesso Q3 residente e scheduler esistente.
Piano4configurazioni:attuale,esempi,revisione,combinazione;384nuovicasi12/area24/settore senza contaminazione template.
Misurare regressioni,correzioni dannose,stile,copertura critica,tempo completo,coda e memoria perdominio.
Rapporto FEW-SHOT-E-REVISIONE.txt109righe scritto;comandoPython legge12artefatti e salvaSHA in few-shot-evidenze.json.
Nessuna modifica al runtime,verificatori,soglie,RFC034 oADR016;nessuna banca di atti riservati acquisita.
Nessuna nuovaRFC di implementazione:decisione attuale è valutazione,confini non spostati.
Produzione restaoff,LoRA proposta e confronto quantizzazioni sospeso;benefici della nuova combinazione da misurare.

<!-- sinapsi:entry 2026-11-05T18:01 -->
## 2026-11-05T18:01 — Verificato hardware punto per punto: KV q4 e Flash Attention già presenti, quattro contesti da32k collaudati; latenza e accuratezza non massimizzate per definizione

Utente precisa che vuole confronto puntuale suVRAM,RAM,latenza e avanzamento rispetto al riferimento.
Sinapsi e ricerche mirate;lettura dei sorgenti,configurazioni e prove archiviate,SSHsolo lettura.
Confermati server4slot/131072totali,KVq4_0,FlashAttentionon,999livelli,cachehost0,4thread.
Distinto ultimo laboratorio1slot da predisposizioneproduzione4×32768già esistente.
Archiviodaylex-capacity-four-long:4richieste21624token HTTP200,picco13686MiB,durate89,305–91,516s.
Pilotarecente1slot:66/66livelliGPU,11108MiBpicco,4833liberiminimi,2048input32output;non pienocontesto.
Quattrocontesti più ampi dell'esempio6k sono prova di capacità,non superiorità di accuracyKVq4.
RetrievalONNXCPU,SQLite e NumPymmap confermati;vectors.npy64846976byte,MemoryCurrent1264451584byte.
Limiti servizio3GiB eCPUQuota4coreequivalenti;nessunbisognodimostrato di riempire128GB.
free-b rileva117,27GiBdisponibili aproduzioneoff e1,47GiBswapusata;non attribuita a pressione o latenze attuali.
Corpus5099pronunce non equivale a massimario ventennale,ram non elimina calcolo o lacune.
Rilettolive-progress:primoevento13ms,operazione10,239s,diff10,268s,fine14,357s;UIgiàprogressiva.
Evidenziato intervallo10secondifinooperazione;streaming non garantisce granularità continua o rapidità.
Predisposizione piùconcreta delriferimento,ma ottimo globaleperformance/accuracy non provato.
CreatoHARDWARE-PUNTO-PER-PUNTO.txt e7SHA inhardware-evidenze.json mediante comandoPython.
Nessunservizioriattivato,nuovotestmodello,modificaruntime oconfigurazione;API/LLMinactiveconfermati.
Restanocaricorealistico,p95/code,confrontoqualitàcache e critico selettivo prima di qualificare miglioramenti.

<!-- sinapsi:entry 2026-11-05T18:08 -->
## 2026-11-05T18:08 — Confermato Q3 come unica base e ordinati i punti aperti RFC034: prove cieche, fonti del critico, copertura e latenza prima dell'attivazione

L'utente esclude il Q8 e conferma il soloQ3 per il seguito.
Richiede i punti ancora colmabili dopo recupero98,48%,storico211 e mancata qualificazione semantica.
Riletti handoff/session eRFC034;nessunSSH,nuova inferenza,test o modifica runtime.
Registrato perimetro soloQ3 inRFC034 e passaggio di consegne;nessunadecisione di eliminare altri file o pesi.
Priorità metodologica:congelare384nuovicasi ciechi con12perarea24persettore,distinti dallo sviluppo.
Priorità tecnica:allineare le evidenze delcritico al redattore tramite contrattoesistente e test di riproduzione.
Qualificare conflitti/insufficienza e distinguere citazione esistente,passaggio sufficiente e risposta corretta.
Conservare sogliegiàfissate e giudizinegativi;nessuna promessa di semantica qualificata tramite solo prompt.
Estensione storico e giurisprudenza guidata da lacune con paritàaree/settori;non inventare testi per date non efficaci.
Ridurre costo delcontesto e correzioni ripetute;misurare latenza completa,code e carico sulQ3.
Esempi brevi italianiperattività proposti dopo diagnosi,confronto controllato senza imporre nuovi framework.
Attivazionedella ricercaguidata subordinata alleprove;produzioneoff non revocata.
Nessuna nuovaRFC necessaria per questa pianificazione;appendice aggiorna soltanto ilperimetro operativo.
Risposta distingue risultato98,48% suregressioni viste daqualifica universale ancora mancante.

<!-- sinapsi:entry 2026-11-05T19:36 -->
## 2026-11-05T19:36 — Diagnosi causale Q3 conclusa: corrette fonti, fusione, vigenza e date identificative; ricerca guidata configurata on, produzione spenta

Richiesta: distinguere limiti delle evidenze dal sistema Q3 e verificare l’attivazione della ricerca guidata.
Solo dedicato SSHgpu, Q3 originale, nessun dato privato o modifica dei pesi; RFC035 prima dell’intervento, ADR017 conclusiva.
576inferenze controllate: evidenza completa189/192, minima188/192; tre falsi assensi ciascuna, zero errori HTTP.
Le omissioni costruite recuperano140 giudizi fornendo prove complete: non una stima della prevalenza reale dei guasti.
Riprodotto campionatore che omette consultazioni/tronca fonti; riusato read_in_sources, frasi/fonti intere e rifiuto oltre budget/scope.
Acquisiti cinque atti ufficiali completi:324articoli; tutti i tredici bersagli assenti recuperati con piani congelati, senza nuova inferenza.
Fusione perdeva un risultato pertinente del ramo riscritto; test primaFAIL, quota uniforme per ramo dopoPASS.
Due quesiti V1 difettosi conservati; V2 corretta sulla fonte, dichiarata sviluppo e non gold indipendente.
V2paritaria96/96 e localizzatori separati96/96; vecchie regressioni128/132 contro130/132, due nuove mancanze documentate.
Il carico con un titolare incontra il limite tre/429; corretto il disegno con quattro titolari, nessun limite rimosso.
Con ricerca on/off il caso storico fallisce: traccia mostra marcatore storico omesso e abbreviazione art. non riconosciuta.
Tre test primaFAIL; corrette temporal/router. Poi isolato falso blocco della data identificativa della legge.
Due test primaFAIL; confronto dei soli span della citazione controURN, senza autorizzare scadenze o quote inventate.
Sei test dedicati e verificatori negativi passano; nessuna soglia di qualifica semantica cambiata.
Stessi quattro flussi finali tuttiHTTP200 senza errori:62,6–109s;13682MiBpicco, nessunOOM/timeout.
Comandi pytest:749WindowsPASS/19skip,149LinuxPASS; RuffPASS; warningStarlette preesistente.
Settemoduli installati, corpus127atti/21388articoli/5099pronunce, storia211integralmente preservata.
release.py prepare/apply/rollback/apply riusciti; final_verify.py44/44PASS, zero unità laboratorio e protezione temporanea rimossa.
LEGAL_QUERY_PLANNING=on,SEMANTIC_AUDIT_MODE=off; API/LLM sempreoff conholdpersistente, CPUretrievalsano.
Rapporto STATO.txt213righe,71artefatti SHA verificati anche server; tentativi precedenti e grezzi preservati.
ADR017 compressa al budget nella stessa patch; RFC035 archiviata, RFC034 aggiornata senza riscrivere misure storiche.
Restano qualifica semantica, casi professionali/indipendenti, copertura storica estesa, quattro regressioni e latenza prolungata.

<!-- sinapsi:entry 2026-11-05T20:45 -->
## 2026-11-05T20:45 — Produzione accesa su richiesta esplicita: Q3 originale, ricerca guidata attiva, servizi persistenti e verifica pubblica completa riuscita

L’utente autorizza esplicitamente l’avvio delle API con le implementazioni consolidate; superato il precedente fermo.
Letti Sinapsi e pratica shipping, controllati servizio di hold e ripristino prima della mutazione.
SSHgpu preflight: API/LLM inattivi e disabilitati, retrievalCPU attivo; GPU senza carico modello, nessun laboratorio.
Verificati hash sette moduli, corpus e intero pacchetto installato contro source-release: package_differences=[].
Binario produzione e binario collaudato identici SHA5cfde6848aeed6f861acb7b6541048813a52072705fff19d933ef9c34a38f281.
Confermati Q3 originale, quattro slot32768,KVq4,FlashAttention,quattrothread; nessun cambio pesi o runtime.
Creato activate.py con backup hold/stato e ripristino del blocco in caso di fallimento dell’avvio.
Eseguito via SSH sul dedicato: rimosso solo holdJSON, conservati dropin, enable e start API/LLM completati.
Atteso health locale del modello e API; /v1/tools e /v1/schema pubblici autenticati HTTP200.
Creato verify.py ed eseguito un flusso autentico su https://api.daylex.it con quesito pubblico art.1325cc al2020.
HTTP200, outcome done, nessun errore; risposta distingue testo storico e applicabilità al caso.
Ricerca guidata effettiva: tre rami, un indizio risolto,venti candidati,zero rami degradati.
Durata30,8s,primoevento0,05s; singola prova funzionale,nessuna pretesa di SLA.
GPU13678/16311MiB; improntaAPI3f37a503c585 e motoreb1-7fe450e confermati.
LEGAL_QUERY_PLANNING=on; SEMANTIC_AUDIT_MODE=off poiché la verifica semantica resta non qualificata.
Nessuna credenziale stampata, nessun documento cliente, training o confronto quantizzazioni.
Archiviati scripts e before/started/verification JSON in /srv/paperagent/operations/production-20261105.
Rapporto e manifest creati localmente e copiati server; sha256sum/Get-FileHash concordi sul rapporto2b062e66b6399df151f3d3f8439dee7ccda489dbb538fb75ebe763cb11f09917.
Ultimo systemctl show: API/LLM/retrieval active running enabled,NRestarts=0 tutti.
Nessun test ulteriore necessario dopo collaudo positivo; restano i limiti corpus,qualifica semantica e carico prolungato RFC035.
Rollback codice esistente richiede prima hold; backup preavvio disponibile,nessun rollback eseguito.

<!-- sinapsi:entry 2026-11-06T12:21 -->
## 2026-11-06T12:21 — Daylex spento con blocco persistente; GPU liberata e worker trainer riattivato

Richiesta esplicita: spegnere API Daylex e liberare risorse hardware per SSH Trainer.
Letti handoff, session, instructions e pratica shipping-to-production; esaminati production_hold.py e unità systemd.
Preflight remoto SSHgpu: API/LLM/retrieval/OCR/grammar/priority attivi; tuning active-exited.
API activeRuns=0; GPU 13678/16311 MiB; worker trainer PID3807249 sospeso dal servizio priority.
Verificato che production_hold.install crea il blocco persistente e arresta API/LLM.
Eseguito sudo python3 source-release/deploy/production_hold.py: PRODUCTION_HELD_OFF.
Eseguito systemctl disable --now per API, LLM, retrieval, grammar, tuning.
Arrestati esplicitamente OCR e priority; reset-failed grammar dopo shutdown anomalo senza processo residuo.
Verifica daylex status: API/LLM inactive+disabled, priority inactive, worker trainer running.
Verifica systemctl show: retrieval, OCR, grammar, tuning inattivi; tutti i persistenti disabilitati, MainPID=0.
Verifica nvidia-smi: 2/16311 MiB, utilizzo 0%, nessun compute process.
Verifica endpoint https://api.daylex.it/v1/tools: HTTP503; production-hold.json presente.
Nessun peso, corpus, codice, dato cliente o servizio del trainer modificato.
Il blocco impedisce riavvii accidentali API/LLM; per nuova attivazione servirà rimuoverlo intenzionalmente.
Resta il CPU governor performance già configurato a livello host: non è occupazione di calcolo Daylex e non è stato alterato.

<!-- sinapsi:entry 2026-11-07T19:38 -->
## 2026-11-07T19:38 — Daylex riattivato su richiesta: blocco rimosso, API e modello attivi, endpoint pubblici verificati

Richiesta esplicita del 2026-11-07: rimettere online Daylex sul dedicato condiviso.
Preflight SSHgpu: API/LLM/retrieval/priority inattivi, hold presente, GPU 2/16311 MiB.
Endpoint pubblico /v1/tools inizialmente 503; nessuna run attiva.
Letti handoff, session, instructions e pratica shipping; esaminati activate.py, daylex.sh, gpu-priority.sh e production_hold.py.
Usata la procedura activate.py già collaudata con root operazione nuova production-20261107.
Primo tentativo con Python di sistema fermo a import pydantic, prima di creare record o rimuovere hold.
Verificato dopo l'errore: record assente, hold presente, API/LLM ancora inattivi.
Ripetuta la procedura con /opt/paperagent/api/venv/bin/python.
Preflight dello script: hash dei moduli installati, corpus, env e binario; modello Q3 originale, pianificazione on, audit semantico off.
Lo script ha salvato backup hold e stati, rimosso hold, abilitato API/LLM, avviato retrieval, modello e API.
Il suo percorso d'errore avrebbe ripristinato hold e stato enabled precedente.
Output: MODEL_READY; started true; /v1/tools 200 e /v1/schema 200 autenticati e non vuoti.
Verifica successiva daylex status: API e LLM active/enabled, priority active, active runs 0.
Retrieval, OCR e grammar active; NRestarts=0 per tutti i servizi osservati.
GPU 13672/16311 MiB, utilization 0% al controllo, modello residente.
Hold assente; endpoint pubblico senza chiave HTTP401, segnale che il gateway risponde applicando autenticazione.
Il worker trainer è ora sospeso dalla priorità GPU Daylex durante la disponibilità del servizio.
Nessun codice, peso, corpus o client modificato; nessuna nuova inferenza su dati cliente.
Audit UI/UX del thread principale rimane indipendente e non è stato toccato.
Restano i limiti di qualifica semantica precedenti e macOS non pubblicato.
