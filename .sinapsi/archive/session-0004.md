# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (219 lines, ~4450 tokens) to archive/session-0003.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0003.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-10-28T09:04 -->
## 2026-10-28T09:04 — Compilata la UI Windows aggiornata e aperta PaperAgent per il test

Obiettivo: aprire l'app per testare la UI.
La build Windows esistente precedeva le modifiche recenti.
Il workspace contiene modifiche UI più recenti, inclusi file WhatsApp.
Eseguito `flutter analyze --no-pub` in paper_agent.
Risultato: No issues found, 4.8 s.
Eseguito `flutter build windows --release` in paper_agent.
Risultato: Built build\\windows\\x64\\runner\\Release\\paper_agent.exe, 61.8 s.
Avviato l'eseguibile Release con Start-Process e directory di lavoro della build.
Verifica di processo: PID 5872, MainWindowTitle PaperAgent.
Nessun sorgente modificato in questo task.
La UI è aperta sul desktop dell'utente; nessun deploy server o pubblicazione release app in questo task.

<!-- sinapsi:entry 2026-10-28T09:07 -->
## 2026-10-28T09:07 — Rigenerato e verificato lo ZIP condivisibile dei sorgenti macOS aggiornati

Obiettivo: indicare lo ZIP condivisibile per macOS.
Trovati due archivi: Daylex-mac.zip alla radice del 24 ottobre e dist/Daylex-mac-0.1.0-b1.zip del 27 ottobre.
Entrambi precedevano le modifiche UI del 28 ottobre.
Il percorso autorevole è `python scripts/release.py source macos`.
Eseguito il comando da paper_agent_server.
Output: `C:\Users\Patrick\Downloads\Daylex\paper_agent\dist\Daylex-mac-0.1.0-b1.zip (152 files, 1081 KB)`.
Verificato testzip: nessun membro corrotto.
Verificati build_macos.sh, LEGGIMI-MAC.txt, whatsapp_bridge/bridge.js e codice UI recente.
Il file whatsapp_bridge.dart dentro lo ZIP coincide byte per byte con il workspace.
SHA-256: 6ced173caeb82cf70726ac36ba93ea86e5ed38c2afa3227b7049f7648b477c87.
L'archivio contiene i sorgenti da compilare su Mac, non un'app macOS già compilata.
Il vecchio ZIP alla radice non è stato modificato.

<!-- sinapsi:entry 2026-10-28T09:09 -->
## 2026-10-28T09:09 — Attivati in produzione i tre tool WhatsApp e verificato il comportamento dell'agente via HTTPS

Obiettivo: attivare i tool WhatsApp per beta tester con build client aggiornata.
La schermata utente mostrava il modello che negava l'esistenza del tool.
Preflight su gpu: API e LLM attive, health ok, zero run attivi.
Il diff precedente aveva identificato solo tools.py e context.py come file backend non allineati.
Eseguiti 92 test Python locali: tutti passati, un warning Starlette preesistente.
Hash locale del pacchetto server prima del deploy: 56a76eb24004.
Caricati tools.py e context.py in staging remoto; SHA-256 confrontati con i locali.
Backup dei due file originali in /opt/paperagent/backups/whatsapp.8isHd8; hash verificati.
Installati soltanto i due file nel package API, con scrittura temp e rename.
Riavviato solo paperagent-api; LLM non riavviato.
Health post deploy: ok=true, source=56a76eb24004, activeRuns=0.
Hash dei file remoti ora coincidono con quelli locali.
Nessun errore journal a priorità err nei tre minuti dopo il riavvio.
GET pubblico HTTPS /v1/tools con token valido restituisce 18 tool.
Fra questi sono presenti whatsapp_status, whatsapp_find_contact e whatsapp_send_message.
Smoke end-to-end sul prompt 'Hai il login a WhatsApp?' eseguito senza invii reali.
Il modello ha chiamato whatsapp_status e ha risposto che WhatsApp non è collegato.
Risposta HTTP 200, nessun errore, 2,8 secondi.
Staging remoto eliminato; backup conservato per rollback.
RFC 007 aggiornato: backend distribuito; pairing e invio reali restano da validare lato client.

<!-- sinapsi:entry 2026-11-01T22:00 -->
## 2026-11-01T22:00 — Audit delle fonti RAG e della configurazione dei flussi documentali installate sul server GPU

Obiettivo: rispondere con evidenze alla domanda sulle fonti RAG e sulla specializzazione del modello.
Nessun file di progetto modificato.
Eseguito start_task e letto integralmente instructions.
Interrogato il grafo Sinapsi prima della ricerca nei file.
Il grafo ha individuato legal/library.py, legal/router.py, legal/build.py, fascicolo.py e llm.py.
Letto deploy/LEGAL-SOURCES.md e il catalogo delle fonti.
La libreria legale comprende Normattiva Codici e atti speciali, più open data Corte costituzionale.
Cassazione, merito, giustizia amministrativa e EUR-Lex non sono nel corpus verificato.
Le ricerche legali usano SQLite FTS5 e BM25, con lookup esatto delle citazioni.
Il fascicolo per conversazione indicizza chunk con FTS5 e ricerca BM25.
Gli allegati PDF, DOCX e scansioni OCR alimentano il contesto del fascicolo.
Prompt stabile, playbook per tipi di atti, tool e controlli sulle citazioni realizzano la specializzazione operativa.
Il bias linguistico sui logit è generato dal corpus italiano e caricato dal client LLM.
Il modello configurato è Qwen3.8-27B-UD-IQ3_XXS via llama-server.
L'RFC 005 dichiara LoRA/QLoRA solo proposta, senza adapter implementato.
Verificato sull'host remoto che la unità LLM non contiene --lora.
Verificato via SSH che API e LLM sono entrambi inattivi al momento del controllo.
Verificato via SSH il DB remoto: 111 atti, 18509 articoli, 5081 pronunce.
Il DB remoto riporta built_at 2026-09-25T20:31:46+00:00; è un corpus snapshot.
Verificati sull'host il file lang_bias.json e il modello configurato.
Aperto: nessuna modifica; riattivazione server non richiesta dall'utente.

<!-- sinapsi:entry 2026-11-01T22:17 -->
## 2026-11-01T22:17 — Migrato endpoint e aggiornamenti Windows su api.daylex.it; DNS legacy e macOS binario restano aperti

Obiettivo: sostituire integralmente il dominio pubblico con api.daylex.it e rimuovere ogni traccia del precedente.
Eseguito start_task e lette le pratiche per contratti, rilascio e fonte unica.
Creato RFC 009 prima del cambio del contratto pubblico.
Verificato DNS: il nuovo e il precedente host puntavano entrambi a 45.155.175.129.
Individuato PUBLIC_HOST come unica definizione nel repository.
Aggiornato PUBLIC_HOST in deploy/common.env.
Rigenerati i file Dart endpoint e canale aggiornamenti.
Incrementato paper_agent/pubspec.yaml a 0.1.0+2.
Staged, validato e installato Caddyfile remoto per api.daylex.it.
Aggiornati common.env nella sorgente remota e in /etc/paperagent.
Verificato HTTPS nuovo host: /v1/tools risponde 503 coerente con API spenta.
Verificato vecchio host: handshake TLS fallisce e Caddy non lo serve.
Eseguiti tests/test_protocol.py: 42 passed.
Eseguito flutter build windows --release: build riuscita.
Verificato che app.so contiene api.daylex.it e non il precedente host.
Pubblicato aggiornamento Windows firmato 0.1.0+2 su /updates/windows.json: HTTP 200.
Rigenerato archivio sorgente Mac b2 e aggiornati i due ZIP di consegna principali.
La vecchia ZIP Mac b1 in paper_agent/dist contiene ancora il vecchio URL.
Tentativo Remove-Item della ZIP b1 bloccato da revisione automatica; non aggirato.
Individuato il record A legacy in Register.it; l'utente ha approvato l'eliminazione.
Computer Use si è fermato perché non poteva verificare con affidabilità l'URL del browser; nessuna eliminazione DNS eseguita.
Restano necessari: eliminare record A legacy, produrre build Mac firmata e reinstallare client già distribuiti con URL incorporato.

<!-- sinapsi:entry 2026-11-01T22:26 -->
## 2026-11-01T22:26 — Audit architetturale Daylex con Sinapsi, test e verifiche su fonti legali e migrazione dominio

Obiettivo: ricostruire architettura e rischi del progetto senza modificare codice.
Sinapsi start_task ha orientato la lettura su mappa, patch recenti e catalogo.
Letti instructions, pratiche, lessons e RFC di dominio e fonti.
graph_stats: 2139 nodi, 2995 archi; 103 nodi code.
Otto query_graph tematiche; get_node e get_neighbors su API, run, fascicolo, fonti, deploy.
Le query di relazione riportano STRUCTURE absent; non sono prova di assenza di chiamate.
Inventario sorgenti/config: 277 file, 49.967 righe; 97 Python, 137 Dart.
Poiché Dart non è indicizzato, conferma diretta su sorgenti e test del client.
Verificato percorso client Flutter→HTTP NDJSON→FastAPI→RunManager→modello/tool→fascicolo e libreria.
Il RAG giuridico usa SQLite FTS5/BM25, snapshot Normattiva e Corte costituzionale.
Il fascicolo usa OCR e SQLite FTS5/BM25 per passaggi pertinenti.
La verticalizzazione usa prompt, playbook, gate, bias lessicale e valutazioni; nessun adapter LoRA osservato.
Test backend: python -m pytest -q -p no:cacheprovider: 349 passed, 3 xfailed, 1 failed.
Il fallimento unico dipende da openssl assente su Windows nell'harness eval.
Flutter analyze --no-pub: no issues found.
Flutter test --no-pub: 277 passed, 1 skipped, 2 failed; riprodotti i due test Dart.
Uno rileva BorderRadius.circular(2) fuori tema; l'altro è un'aspettativa di colore letterale obsoleta.
DNS: api.daylex.it → 45.155.175.129; vecchio hostname NXDOMAIN; HTTPS manifest nuovo 200/TLS verificato.
Remote: Caddy attivo, API e LLM inattivi; quindi nessuna prova live del flusso legale attuale.
Il vecchio ZIP mac b1 contiene ancora due file Dart con dominio legacy; il nuovo ZIP b2 e Windows b2 sono presenti.
Client già installati: update URL compilato resta vecchio; server.json può preservare override vecchio.
DB legale remoto costruito 2026-09-25, 111 atti, 18509 articoli, 5081 pronunce; manca gaps.
Con DB legacy, Library.unknown ritorna False e router può dire NON ESISTE per una lacuna di fonte.
Baseline eval Qwen3.8 27B del 15 ottobre: 46/48 scenari, 83/84 fatti, 45/48 precedenti, 9/12 stress dopo fix.
Non eseguita revisione manuale letterale di 49.967 righe; inventario/test e tracing mirato dichiarati come tali.
Nessun file sorgente modificato in questa sessione.

<!-- sinapsi:entry 2026-11-01T23:43 -->
## 2026-11-01T23:43 — Corretti gap delle fonti, importi negli atti, regressioni P1/P2 e migrazione Daylex; verificati deploy e test live

Obiettivo: correggere i weak point emersi nello scan e nella migrazione Daylex, con prova live.
Router legale: una citazione assente dallo snapshot viene detta non verificata, non inesistente.
Build Normattiva: GET senza Content-Type JSON; solo 404 prova assenza, 409 viene ritentato.
Nuovo validatore legal.sqlite: schema, FTS, gap, freschezza e SHA delle sorgenti.
Deploy legale richiede DB e bias coerenti; backup del precedente e installazione atomica.
DB live rigenerato da fonti ufficiali: 111 atti, 18.512 articoli, 5.099 sentenze, 0 gap.
Health espone legalBuiltAt senza bloccare l'event loop.
Client: reset dell'indirizzo salvato; Windows e sorgente Mac b3, dominio api.daylex.it.
Eval live iniziale: 23/24 scenari, 192/194 check; diffida mostrava 18.450 cifre contro 18.455 lettere.
Eval ripetuto senza gate: 1/3 diffide, 43/45 check; mismatch 2/3.
Implementato moneywords: spelling italiano canonico, vicinanza euro, centesimi e varianti osservate.
Gate senza budget rifiuta un atto incoerente prima dell'app con grafia corretta; hook controlla la risposta.
Eliminati tre xfail: linguaggio di servizio, update identico nello stesso run, memo precedente.
Il replay no-op confronta il blocco completo, così una modifica di stile resta valida.
Guida diffida preserva la citazione D.Lgs. 231/2002 senza conversioni/date non verificate.
Eval numerico corretto: parola completa, varianti del termine, coerenza documento e risposta.
Verifica locale finale: pytest 382 passed; Ruff passed; Flutter 280 passed, 1 skipped, analyze clean.
Verifica live dopo gate completo: 3/3 diffide, 51/51 check.
Verifica live sul codice finale: 1/1 diffida, 17/17 check.
HTTPS update manifest 200, API protetta 401, TLS verify 0.
API e LLM riportati allo stato inactive; worker GPU ripreso, PID 3807249 stat Ss.
Hash dei moduli sorgente e installati identici; RFC 011 segnata IMPLEMENTED.
Residuo: dist/Daylex-mac-0.1.0-b1.zip contiene il vecchio dominio; revisione automatica ne ha respinto la cancellazione.
Client già installati col vecchio URL richiedono reinstallazione manuale dopo hard cut.

<!-- sinapsi:entry 2026-11-01T23:50 -->
## 2026-11-01T23:50 — Audit della separazione epistemica fra fascicolo, fonti legali RAG e inferenze nell'agente Daylex

Audit richiesto: come Daylex usa RAG come consultazione e separa fonti dell'utente da inferenze.
Sinapsi start_task e istruzioni lette prima dell'indagine.
Sinapsi query_graph su FASCICOLO, FONTI VERIFICATE, user_message, sources_for.
get_node su SYSTEM_PROMPT, user_message, sources_for, as_productions, audit, origins e read_in_sources.
Conferma nel filesystem: context.py L80-119 assegna agli allegati i fatti e alle fonti legali norme/sentenze.
Le citazioni di fatti in chat sono file e pagina; negli atti diventano doc. N.
I precedenti sono separati dai fatti del nuovo processo e mantengono numero/pagina.
user_message etichetta separatamente FASCICOLO e FONTI VERIFICATE prima della richiesta.
Il prompt dichiara allegati, fonti e output dei tool dati da analizzare, non istruzioni.
sources_for seleziona norme citate nella richiesta, temi, anchor, passi degli allegati e ricerca lessicale.
Il catalogo normativo è presentato come testo ufficiale, non come fonte autonoma denominata RAG.
dispatch.as_productions normalizza citazioni negli atti e sopprime riferimenti a note interne.
gates._sources usa router.audit prima che testo nuovo raggiunga l'app.
router.audit controlla citazioni di atti e sentenze rispetto alla library, ma solo per tool WRITES_TEXT.
analysis.validate_analysis richiede citazione letterale e doc/pagina per fatti; articolo presente in library per norme.
Le inferenze della scheda sono derivate da elementi validati, ma il testo del ragionamento resta generato dal modello.
Non emerge un gate che proibisca la menzione del canale RAG o FONTI VERIFICATE nella risposta finale.
POST_REPLY_HOOKS valida lingua, importi, omissioni, critiche, claim di modifica, non provenienza di ogni frase.
read_in_sources unisce fonti legali e consultazioni; checks.invented accetta importi letti come non inventati.
Quindi la separazione epistemica è forte nelle etichette e in parte nella scheda strutturata, non completa in chat.
Nessun codice modificato e nessun test avviato: conclusione ancorata alle linee ispezionate.
Raccomandazione: provenienza tipizzata per claim, precedenza fattuale allegati, audit deterministico della risposta.
