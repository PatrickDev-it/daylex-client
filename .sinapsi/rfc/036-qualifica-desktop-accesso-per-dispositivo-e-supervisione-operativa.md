# RFC 036 — Qualifica desktop, accesso per dispositivo e supervisione operativa

Stato: implementazione locale autorizzata dall’utente il 7 novembre 2026; produzione ferma.

## Problema e prove
L’app contiene LocalStore atomico, recupero indice e updater Ed25519/SHA256, già esposti in UI.
AgentServerConfig conserva invece token in ~/.paperagent/server.json; caller autorizza la chiave senza dispositivo.
Mancano console amministrativa, presenza utenti, analitiche aggregate e stato manutenzione nel client.
Il vincolo production-hold del 6 novembre resta in vigore: nessun avvio GPU o deploy implicito.

## Contratti e responsabilità
Credenziali e segreto casuale di installazione nel deposito protetto del sistema operativo, con migrazione verificata.
Le richieste client portano un header dispositivo; server conserva solo l’hash e associa atomicamente chiave/dispositivo.
Un database SQLite operativo possiede associazioni, presenza, richieste e manutenzione; transazioni serializzano i claim.
Non è attestazione hardware: la copia intenzionale di chiave e deposito protetto non è prevenibile dal solo software.
Enforcement configurabile per una finestra di migrazione; distribuzione nuova richiede enforcement attivo.
Token operatore preesistente resta destinato agli strumenti; console usa una credenziale admin separata, mai inclusa nel client.
Console protetta: elenco utenti/ultimo contatto, revoca, reset associazione, richieste recenti, durate medie/p95/errori e aree.
Richieste registrate dopo invio; nessuna digitazione, bozza o allegato integrale acquisito dalle analitiche.
Testo richieste disponibile solo con raccolta configurata e informativa accettata nel client; retention limitata.
Le aree indicano sezioni applicative; localizzazione geografica sospesa in attesa di precisazione dell’utente.
Presenza via heartbeat con scadenza; console mostra freschezza e stato offline, non finge websocket o utenti attivi.
Manutenzione blocca nuovi lavori, preserva accesso ai dati locali e flussi già in corso; avviso persistente e dettagli in popover.
Lo stato di servizio deve restare raggiungibile anche quando il modello è fermo: fallback statico Caddy separato dal processo API.
Riutilizzare updater esistente, verificare integrità nuovamente prima dell’installazione e preservare rollback/dati locali.
Non alterare schema documenti o protocollo agente: estensioni opzionali e contratto operativo separato versionato.

## Alternative escluse
Fingerprint hardware invasivo o identificatore pubblico clonabile come unico fattore; password condivise nel client.
Raccolta invisibile di tastiera/bozze; log illimitati dei contenuti; dashboard con statistiche inventate.
Secondo updater o database dei documenti: duplicano responsabilità già presenti.

## Verifica e rollback
Test concorrenti due dispositivi/stessa chiave: un solo vincitore, associazione persistente al riavvio, revoca immediata.
Test isolamento admin/client, manutenzione, metriche stream completo/errore/cancellazione, retention e informativa.
Test vault/migrazione fallita senza perdita del token, dati corrotti/versione futura, aggiornamento manomesso rifiutato.
Flutter analyze, suite Flutter e server, build Windows e controllo visivo finestre desktop con dati sintetici.
macOS: verifica sorgenti/configurazione; build, firma e notarizzazione richiedono host macOS e certificati.
Rollback server: vecchia API ignora nuovi header; enforcement disattivabile esplicitamente nel deploy precedente.
Rollback app successivo alla migrazione richiede reinserimento chiave nei client precedenti: non ricreare copie in chiaro.
Rilascio definitivo subordinato a prove reali installazione/aggiornamento firmato su entrambi i sistemi.

## Dipendenza emersa nel confezionamento
npm audit del connettore WhatsApp 1.34.2 rileva sei dipendenze ad alta severità, incluse estrazioni ZIP e WebSocket.
Il registro indica correzione 1.34.7; aggiornamento puntuale proposto con lockfile, senza audit fix --force.
Verificare audit successivo, API Client/LocalAuth usate e avvio headless con browser installato; nessun account o messaggio reale.
Puppeteer cambia versione maggiore internamente: collegamento WhatsApp reale su entrambi i sistemi resta gate distributivo.

## Esito locale e condizioni ancora aperte
Implementazione completata localmente nella build 0.1.0+14; ADR018 registra i contratti adottati.
Flutter: 343 test riusciti, 1 escluso; analyze senza rilievi; Windows release compilata e confezionata.
Server: 757 test riusciti, 19 esclusi; test_qseries_place escluso su Windows perché richiede fcntl Linux.
Vault Windows verificato tramite integration_test nativo; lock concorrente verificato con due processi Dart.
Installer effettivo: aggiornamento, eliminazione binari obsoleti, riavvio, SHA errato, rollback e cancellazione verificati.
Modalità detached e moduli PowerShell ereditati erano cause distinte: corretti con avvio confermato e moduli di sistema.
Console collaudata in browser, tre larghezze, nessuna eccezione; inspector senza FAIL, un WARN sulla diversa densità dei pannelli.
macOS: pipeline firma/notarizzazione aggiunta, controllata sintatticamente; non eseguita su hardware Apple.
Il tentativo WhatsApp 1.34.7 aumentava i rilievi: ripristinata 1.34.2 con override compatibili ws8.21.0 e tar-fs2.1.4.
Audit npm passa da 6 a 4 rilievi high: resta extract-zip senza patch e la sua catena Puppeteer/WhatsApp.
Browser headless locale e API Client/LocalAuth verificati; nessun account WhatsApp o messaggio reale usato.
Windows resta privo di firma Authenticode; documenti JSON non cifrati, snapshot senza quota/GC automatica.
Rapporto e hash: docs/desktop-readiness-2026-11-07; nessun archivio pubblicato, nessuna API/GPU riattivata.
RFC resta aperta per test Mac, firme distributive, dipendenza ZIP residua, prova su installazioni pulite e migrazione client/server.

## Estensione di collaudo del 7 novembre
L’utente autorizza repository privata e CI per OS: GitHub PatrickDev-it/Daylex, senza credenziali o dati cliente.
Il runtime MSVC e' una dipendenza gia' presente nei binari, ma assente nello ZIP b14: una VM con Visual Studio maschera il difetto.
Includere i redistributable individuati da CMake InstallRequiredSystemLibraries nella cartella eseguibile, senza installazioni globali.
Esclusi download DLL non ufficiali e assunzione che ogni cliente abbia Visual Studio; fallire se CMake non trova i runtime.
Prova falsificante: controllo ZIP prima/dopo e verifica che il processo carichi i runtime dalla propria cartella, anche su Windows 11.
I 20 test prima esclusi sono ora passati; Linux completo782/0skip. macOS reale compila e verifica i pacchetti universali.
Produzione riattivata da altro thread il7novembre19:38: stato di fermo sopra e' storico; nessun deploy desktop in questa RFC.

## Risultati aggiuntivi verificati
Run completo GitHub42409647107 riuscito: Linux782/0skip, Windows343, Mac331 per architettura e vault nativi.
Mac ARM e Intel producono DMG/ZIP universali con firme ad-hoc verificate; notarizzazione resta aperta.
Guardia Mach-O corretta con4regressioni: la vecchia versione ne fallisce3 per intestazioni otool universali.
Aggiornamento locale reale b14->b15 e ritorno b14 riusciti, dato sintetico conservato; quattro scenari guasto verificati.
Login locale sbloccato con una chiave scoped dedicata, verificata HTTP200 e conservata solo nel vault protetto.
API/LLM attivi; /v1/client/status restituisce404: enforcement e console nuove non sono ancora in produzione.
Prova Windows11 su ARM64 build26200 esegue x64 in emulazione; non certifica Windows11 x64 nativo.

Run42410990670 SUCCESS: Windows corretto343test+vault, quattro scenari updater, avvio e runtime app-local.
Windows11 ARM64 Enterprise26200: stesso ZIP x64 avviato, DLL VC++ caricate dalla directory del pacchetto.
ZIP CI SHA256 fb4a4fad55d81acee8b6b771f4f0da80b0a25836df367ef540c254a1cc1e6087.
Rapporto finale e hash: docs/desktop-backtest-2026-11-07; gate distributivi residui espliciti, RFC ancora aperta.
