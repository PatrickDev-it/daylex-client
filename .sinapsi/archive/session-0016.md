# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (107 lines, ~4466 tokens) to archive/session-0015.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0015.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-11T23:35 -->
## 2026-11-11T23:35 — Analisi rete e Cloudflare: api DNS only confermata, origine a Francoforte a ~20 ms, margini di rete piccoli (<=100 ms) rispetto a LLM e intent gate

Obiettivo: capire se a livello Cloudflare ci sono massimizzazioni per utenti in Italia/Roma. Solo misure in lettura; nessuna modifica a codice, Cloudflare o produzione.
Misure dalla connessione dell'utente: api.daylex.it risolve diretto su 45.155.175.129 (nessun cf-ray, Via Caddy): il cambio DNS only richiesto dal handoff e stato fatto. TCP 24-43 ms, TLS 71-101 ms, TTFB 92-132 ms a connessione fredda; tracert 11 hop, ~20 ms RTT, percorso pulito.
Origine geolocalizzata a Francoforte (ipinfo, AS213250 ITP-Solutions). Dal server: ALPN h2, TLS 1.3, Caddy ascolta UDP 443 (HTTP/3 annunciato con Alt-Svc), ufw inattivo; raggiungibilita UDP dall'esterno non verificata.
Sito via Cloudflare MXP: HTML cf-cache-status DYNAMIC con Cache-Control no-cache, TTFB ~135 ms; asset installer HIT, TTFB ~72-79 ms; Brotli attivo; installer cache immutable.
Codice: Caddyfile.in /v1/* ha flush_interval -1 (streaming NDJSON corretto) ma nessun encode; http_agent_client.dart riusa un solo HttpClient ma non imposta idleTimeout (default Dart 15 s, quindi nuova connessione dopo pause lunghe, ~100 ms).
Limiti: misure da una sola connessione/ISP, curl di Windows senza HTTP/2 (ALPN verificato dal server con openssl); nessun accesso al pannello Cloudflare (nessun token), quindi impostazioni del pannello non verificate; DMG da 152 MB non verificato in cache.
Aperto: decisioni utente su cache HTML sito, idleTimeout client, encode su API (da misurare prima).

<!-- sinapsi:entry 2026-11-12T05:33 -->
## 2026-11-12T05:33 — Decodifica speculativa ngram-map-k in produzione dopo A/B su 4 suite (-11% tempo, qualita pari); SSH solo chiavi + fail2ban; API rifiuta corpi grandi senza chiave; Cloudflare configurato

Obiettivo: chiudere il test di decodifica speculativa autorizzato dall'utente, applicare le ottimizzazioni di rete, configurare Cloudflare e le due correzioni di sicurezza.
A/B ngram-map-k: specevals.sh (unit paperagent-specevals) ha eseguito run_evals --repeat 2, fascicolo_e2e, precedent_e2e --repeat 2, stress a concorrenza 3 (0 risposte 429) su produzione e poi su istanza paperagent-spectest, con timer di rollback e ripristino automatico (paperagent-llm healthy 05:22).
Risultato: controlli 517/621 contro 504/621, durata 7667 s contro 8600 s (-11%), 46% dei token proposti accettati, stesso tasso di run "Non riesco a completare la richiesta" (6 contro 5; 3 contro 4). /props mostra speculative.types none anche quando e attiva: verificato via journal e /proc cmdline.
Deploy: LLM_SPEC_TYPE=ngram-map-k in deploy/llm.env (corretto anche il commento language_bias) e --spec-type ${LLM_SPEC_TYPE} in deploy/paperagent-llm.service; test_config verifica che ogni ${KEY} della unit sia definita. Installato con backup in /srv/paperagent/operations/specdecode-20261112/, healthy, smoke run_evals 13/13.
Sicurezza: drop-in sshd 00-daylex-hardening.conf (no password, no root), verificato da fuori; fail2ban 1.1.0 jail sshd mode=aggressive, findtime 1h (la modalita normal ignorava i tentativi solo-chiave; fail2ban-regex: 1895 contro 1021 righe sulle ultime 6 ore, 0 login accettati riconosciuti).
API: BodyLimit rifiuta POST/PUT/PATCH sopra 64 KB o chunked senza chiave nota prima di leggerli (KEY_REFUSED unica). tests/test_body_admission.py falliva prima e passa dopo; suite 808 pass. Hotfix solo app.py sopra 9300ab1832b5, sorgente 20eb89b3564b via rollout-api.sh. Da fuori: 110 MB senza chiave -> 401 in 0,22 s con 80 KB inviati; con chiave arriva alla route (422); admin 200.
Rete: header della cache del sito (s-maxage=60) in produzione e nel repo (site.caddy riallineato alla produzione); Cloudflare impostato dall'utente e verificato (cache rule HTML, Full strict, TLS 1.2 minimo, Always Use HTTPS off, Respect Existing Headers). Il proxy sull'API e stato misurato e scartato. Lo streaming NDJSON passa da Cloudflare senza buffering (6 tempi di arrivo distinti su 8 eventi). Client Dart idleTimeout 2 min (flutter test 343 pass), non ancora rilasciato.
Aperto: entrambe le colonne A/B sono molto sotto il baseline del 15 ottobre; circa 10% dei run si arrende; non ancora diagnosticato. evals/BASELINE.md aggiornato.

<!-- sinapsi:entry 2026-11-12T08:21 -->
## 2026-11-12T08:21 — Ritirata la decodifica speculativa ngram-map-k su richiesta dell'utente: modello Qwen3.8-27B Q3 riportato alla configurazione precedente

Obiettivo: richiesta esplicita dell'utente di rimettere subito il modello com'era prima di ngram-map-k (Qwen3.8-27B Q3).
Fatto: con activeRuns=0 ripristinati /etc/paperagent/llm.env e /etc/systemd/system/paperagent-llm.service dai backup *.before in /srv/paperagent/operations/specdecode-20261112/ (le versioni con map-k salvate come *.with-mapk), daemon-reload, restart di paperagent-llm.
Verifica: healthy; cmdline del processo senza --spec-type, modello Qwen3.8-27B-UD-IQ3_XXS, --parallel 4, --ctx-size 131072; nessuna riga "draft acceptance" nel journal; run_evals --only diffida_norme_giuste,fuori_ambito 13/13 (46 s).
Repo allineato: tolto --spec-type da deploy/paperagent-llm.service (identico alla produzione) e LLM_SPEC_TYPE da deploy/llm.env (resta un commento sulla misura e sul ritiro); tests/test_config.py 11 pass. evals/BASELINE.md annota il ritiro.
Prima della domanda all'utente ho verificato che sul server non esiste una copia del codice API di ottobre (backup piu vecchio 4 novembre); l'utente ha chiarito che intendeva solo il livello del modello. API (hotfix BodyLimit 20eb89b3564b), SSH e fail2ban invariati.
Aperto: il calo di qualita rispetto al 15 ottobre resta presente in entrambe le configurazioni e va diagnosticato.

<!-- sinapsi:entry 2026-11-12T09:29 -->
## 2026-11-12T09:29 — App rilasciata: build desktop 1501 (idleTimeout 2 min) pubblicata e verificata su Windows/macOS/Linux via daylex-client; verifiche CI riparate per Cloudflare (UA); PWA bloccata da beacon Cloudflare, fix Caddy no-transform in attesa di permesso

Obiettivo: "rilascia l'app" (client con idleTimeout 2 min della sessione precedente).
Scoperta: il rilascio NON passa da paper_agent/ locale né da paper_agent_server/scripts/release.py: la fonte è il repo GitHub pubblico PatrickDev-it/daylex-client (app/, scripts/, workflows release.yml e web.yml). Push su main = build Windows/macOS/Linux firmati e pubblicati su api.daylex.it/updates, più sito e PWA. Il paper_agent locale è divergente (manca il trasporto web, il branding): portata solo la singola modifica.
Commit c006028: idleTimeout 2 min in http_agent_client.dart; il trasporto web (http_transport_web.dart) riceve un campo idleTimeout inerte. Verifica locale: flutter analyze pulito, flutter test 347 pass/4 skip, flutter build web OK.
Problema 1: le verifiche post-pubblicazione leggevano daylex.it con urllib; Cloudflare risponde 403 allo UA Python-urllib (riprodotto da locale; altri UA 200). recover.yml rilanciava fino ad attempt 3 e poi ogni ora: ogni tentativo pubblicava una nuova build (1402 pubblicata, attempt 3 cancellato a mano).
Commit 1edc...(Read the live site with a named User-Agent): scripts/live_http.py unico punto con UA dedicato e no-cache, usato da verify-live/site/web; tests/test_live_checks.py fallisce senza la correzione e passa con essa.
Risultato desktop: run 43188119626 success, LIVE build 1501 su linux/macos/windows; manifest serviti verificati con la chiave RELEASE_PUBLIC_KEY da qui; sito release.json punta a b1501.
Problema 2 (aperto): la verifica PWA fallisce su /app/index.html. Diagnostica aggiunta (commit [skip ci]) e run web dispatch: Cloudflare Web Analytics (configurazione automatica) inietta beacon.min.js di static.cloudflareinsights.com in index.html per una parte delle richieste (2007 byte contro 1640). Il file sul server è identico in tutte le release.
Fix proposto: Cache-Control "no-cache, no-transform" su handle_path /app/* in /etc/caddy/sites-enabled/daylex.caddy (+ download_site/site.caddy e scripts/daylex-site.caddy del client repo, che è rimasto indietro rispetto alla produzione). Tentativo bloccato dal classificatore dei permessi: non applicato, nessun file di produzione toccato.
Intanto recover.yml rilancia la PWA (attempt 2-3, poi dispatch orario): ogni rilancio ripubblica solo la PWA con nuova build.

<!-- sinapsi:entry 2026-11-12T09:40 -->
## 2026-11-12T09:40 — Verifiche di consegna verdi: Caddy no-transform su PWA e pagine del sito (ok utente), PWA e sito b2301 verificati LIVE; blocco macOS diagnosticato come Gatekeeper su build ad-hoc non notarizzata

Obiettivo: chiudere il ciclo di ripubblicazione della PWA e rispondere al blocco dell'app macOS segnalato dall'utente.
Caddy (autorizzato esplicitamente dall'utente): /etc/caddy/sites-enabled/daylex.caddy, handle_path /app/*: Cache-Control "no-cache, no-transform"; pagine del sito (@page): aggiunto no-transform a "public, max-age=0, must-revalidate, s-maxage=60". Backup in /srv/paperagent/operations/pwa-notransform-20261112/ (daylex.caddy.before, daylex.caddy.before-site). caddy validate OK, reload, caddy/api/llm active.
Motivo: Cloudflare Web Analytics automatico inietta beacon.min.js nell'HTML per una parte delle richieste (visto in CI: 2007 byte contro 1640), rompendo le verifiche a hash; la CSP lo bloccava comunque, quindi nessuna misura persa. La cache rule HTML 60s continua a funzionare (EXPIRED/MISS su / e release.json).
Allineate a produzione entrambe le copie: download_site/site.caddy e daylex-client scripts/daylex-site.caddy (era indietro: management 404, X-Robots-Tag, s-maxage). Commit [skip ci] per non ripubblicare il desktop.
Verifica: run web.yml 43192594641 success: LIVE PWA b2301 (95 asset firmati) e LIVE website b2301 (asset, installer). Recover successivo: skipped. Desktop resta 1501 verificato.
macOS: utente segnala "Daylex non è stata aperta - Apple non è in grado di verificare...". Evidenza: nessun segreto APPLE_* su GitHub, CI usa build_macos.sh --adhoc (log: "App non notarizzata"). Il messaggio è quello di Gatekeeper per app integra non notarizzata con quarantena (danneggiata avrebbe altro testo); le build locali non hanno com.apple.quarantine. Dati all'utente: sblocco Apri comunque o xattr -dr, comandi di prova (xattr -p, codesign --verify), tre strade (script curl gratuito, notarizzazione a pagamento, lasciare). In attesa di scelta; nessuna modifica fatta per macOS.

<!-- sinapsi:entry 2026-11-12T09:51 -->
## 2026-11-12T09:51 — Aggiornamento in-app che non riavvia l'app: causa trovata su Windows (exitApplication cancelable risponde subito "cancel", l'app uccide il proprio installer), correzione e test pronti nel clone daylex-client, push bloccato dai permessi

Obiettivo: l'utente segnala che dopo l'aggiornamento avviato dall'app, l'app non si riapre né su Windows né su Mac.
Evidenza Windows: %APPDATA%\PaperAgent\logs\update.log su questa macchina: alle 10:42 e 10:44 "installer: waiting for the app to quit" seguito 100 ms dopo da "the app did not quit: the installer gives up". Anche il 2 novembre lo stesso.
Causa (letta nel sorgente del motore Flutter 3.47.9, platform_handler.cc): SystemExitApplication con tipo cancelable risponde sempre "cancel" e poi chiude l'app in modo asincrono. update_controller.install() leggeva cancel, chiamava updater.kill() sul PowerShell installer e l'app si chiudeva comunque: niente installazione, niente riavvio. Su Windows l'aggiornamento in-app non ha mai funzionato.
macOS (FlutterEngine.mm): il motore aspetta la risposta reale e chiama terminate; il difetto sopra non si applica in quel modo. Causa Mac NON verificata: serve ~/Library/Application Support/PaperAgent/logs/update.log dall'utente.
Correzione (clone scratchpad client-repo, NON pubblicata): install() usa WidgetsBinding.instance.handleRequestAppExit() (gli stessi gestori del pulsante di chiusura: salvataggio o dialogo) e chiude il processo con UpdateEnvironment.quit (default exit(0), sostituibile nei test). Rimossi import inutili.
Test: due nuovi test in test/update_test.dart (_FakeProcess, restart con AppLifecycleListener): "quits for the installer..." fallisce sul flusso vecchio (Expected 1, Actual 0) e passa con la correzione. flutter analyze pulito, flutter test 349 pass/4 skip.
Il commit+push su main (che pubblica una nuova build) è stato bloccato dal classificatore permessi come Production Deploy: niente commit, niente push. In attesa di ok dell'utente.
Nota: le installazioni attuali (1501) hanno ancora il difetto: per arrivare alla versione corretta servirà un'installazione manuale una volta da daylex.it (su Windows l'installer in-app viene sempre ucciso).

<!-- sinapsi:entry 2026-11-12T10:08 -->
## 2026-11-12T10:08 — Pubblicata la correzione dell'aggiornamento in-app: desktop build 1601 e PWA/sito b2401 verificati LIVE con firme valide

Obiettivo: pubblicare la correzione dell'aggiornamento in-app dopo conferma esplicita dell'utente ("confermo la pubblicazione").
Commit su daylex-client main: update_controller.install() usa WidgetsBinding.instance.handleRequestAppExit() e UpdateEnvironment.quit al posto di exitApplication(cancelable); test/update_test.dart con due test (uno fallisce sul flusso vecchio). Solo 2 file nel commit.
Pipeline: Build and publish desktop 43195315814 success (15m35s), Build and publish PWA 43195315637 success; recover skipped (nessun rilancio).
Verifica CI: LIVE linux/macos/windows build 1601 (sito e updater firmato), LIVE PWA b2401 (95 asset firmati), LIVE website b2401.
Verifica da qui: api.daylex.it/updates/{windows,macos,linux}.json = build 1601, firma verificata con RELEASE_PUBLIC_KEY di deploy/common.env; daylex.it/release.json build 1601 con installer Windows e DMG macOS 1601.
Aperto: le installazioni esistenti (1501 e precedenti) hanno il difetto nel codice vecchio: per ricevere 1601 serve una reinstallazione manuale da daylex.it una volta. Mac: causa del mancato riavvio non verificata, in attesa del log update.log dell'utente; Gatekeeper ad-hoc ancora da decidere (curl o notarizzazione).
