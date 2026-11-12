# RFC 037 — Download desktop su daylex.it e setup Windows per utente

Stato: completata per sito e distribuzione Windows in anteprima; DNS/TLS verificati il7novembre20:33UTC.

## Obiettivo
Pubblicare pagina download e setup guidato Windows; macOS resta esplicitamente non disponibile.
Il dominio attualmente punta a 195.110.124.133; il server API è 45.155.175.129.
La modifica DNS è richiesta al proprietario; il deploy statico precede il cutover.

## Contratto
Una release.json nel sito definisce versione, archivio sorgente, hash e piattaforme disponibili.
Il build valida lo ZIP, genera setup per utente e pagina con metadati del setup effettivo.
Setup in LocalAppData/Programs/Daylex, collegamenti e disinstallazione; dati AppData/PaperAgent preservati.
VC runtime app-local da Visual Studio Redist per evitare dipendenze mancanti e richiesta amministratore.
Il setup non sostituisce il formato ZIP dell'updater esistente e non modifica autenticazione/backend.
Windows è una build di anteprima non firmata; i gate dell'audit desktop restano documentati.
Nessuna pubblicazione del pacchetto Mac di soli sorgenti come installer.

## Deploy e rollback
Directory dedicata /srv/daylex-site, release immutabile e collegamento current atomico.
Configurazione Caddy del sito separata; backup prima dell'import, validate prima del reload.
Nessun riavvio API/LLM o modifica alle loro route; verifica HTTP401 API prima e dopo.
Rollback: ripristino Caddy precedente e precedente target current, reload solo dopo validate.
Il template di deploy deve mantenere l'import opzionale per non cancellare il sito in futuro.

## Verifica
Compilazione setup; installazione/disinstallazione isolata senza cancellare dati utente.
Browser desktop/tablet/mobile, controlli tastiera, link e stato macOS; hash pubblico del file.
HTTPS dominio verificato dopo propagazione DNS; se manca, comunicare il blocco senza dichiarare online.

## Precisazione prerequisito
Il Redist app-local non è disponibile nel toolchain installato.
Si include invece vc_redist.x64.exe ufficiale Microsoft con firma verificata.
Setup controlla runtime x64 >=14.42 e, solo se assente, avvia il prerequisito con consenso UAC.
Fallimento o annullamento impediscono l'installazione; riavvio3010 viene comunicato senza riavvio automatico.

## Esito 7 novembre
Setup71,165,012byte pubblicato in anteprima su https://api.daylex.it/updates/app/.
SHA256:68800cdbb4a47180449b7ef89b8fd4c7bb2c98f806d5ba14d2d4a69716bfb900.
Installazione/disinstallazione isolata PASS;5903file verificati e mirror aggiornamento conserva uninstaller.
Il payload risiede in Daylex/app; metadati di disinstallazione nella directory superiore.
Browser3larghezze PASS anche sul preview HTTPS; controlli tastiera, FAQ, piattaforme e assenza overflow.
Caddy validato e ricaricato, API/LLM rimangono attivi; HTTP401 senza chiave prima/dopo.
Route apex200 e redirect www301 provati tramite header Host sul certificato API esistente.
DNS apex ancora195.110.124.133: utente interpellato; cambio a45.155.175.129 necessario, HTTPS apex non qualificato.
Sito statico e installer pronti; RFC resta aperta per cutover DNS e verifica TLS del dominio finale.

## Correzione prerequisito e revisione installer
CMakeCXXCompiler.cmake conferma toolchain MSVC14.50.35717 (compiler19.50.35721).
Il minimo VC runtime viene quindi fissato a14.50.35719, centralizzato in release.json.
Installer revision2 usa un nome diverso per rispettare immutabilità dei download già pubblicati.
Il runtime14.42 originariamente ipotizzato non è una base qualificata per questo toolchain.

## Pubblicazione finale revision2
Release b14-r2-20261107 attiva; installer71,164,547byte.
SHA256:e27ffa6d6ec36c654dffd0af582ed8bd80148a09a83cb7fdc1b12442a81e1971.
Setup e browser riprovati PASS; risposta HTTPS completa verificata con SHA sul server.
Anche template Caddy remoto esteso con il solo import siti, con backup per rollback.
Download completo da workstation non qualificato: prova precedente interrotta al limite60secondi dopo19.6MB.
Il blocco residuo del dominio finale resta il DNS; macOS resta non scaricabile per richiesta utente.

## Chiusura cutover dominio
Utente conferma cambio DNS; resolver1.1.1.1 e server risolvono45.155.175.129.
Reload forzato della stessa configurazione Caddy per interrompere il backoff ACME del vecchio DNS.
Certificati ottenuti per daylex.it e www; curl da workstation senza bypassTLS verifica200 e redirect301.
Installer200/71164547byte, SHA risposta HTTPS completa dal server coincide con manifest revision2.
Browser https://daylex.it/ PASS1440/768/390, anche sotto CSP finale; API/LLM ancoraactive e API401.
DNS/TLS risolti; restano i gate separati di firmaWindows, macchina pulita e futura distribuzioneMac.
