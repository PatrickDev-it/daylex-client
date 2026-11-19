# PaperAgent (app desktop)

L'app Flutter con cui l'avvocato lavora: chat con l'agente, documenti, fascicolo degli allegati. L'agente gira sul server (`../paper_agent_server`), l'app ci parla via HTTP.

## Collegare l'app al server

L'indirizzo del server è già nell'app: `lib/features/agent/data/server_endpoint.g.dart`, generato da `PUBLIC_HOST` in `paper_agent_server/deploy/common.env` (unico punto in cui si scrive il dominio; dopo averlo cambiato: `python scripts/gen_dart.py` e una nuova build).

All'avvocato serve solo la sua **chiave di accesso**, emessa sul server con

```
powershell -ExecutionPolicy Bypass -File paper_agent_server\deploy\daylex.ps1 key add "Studio Rossi"
```

che la stampa una volta sola (`dlx_…`). L'avvocato la incolla in **Impostazioni → Agente → Chiave di accesso**: l'app la verifica col server e la salva in `.paperagent/server.json` nella cartella utente (`%USERPROFILE%` su Windows, `$HOME` su Mac e Linux). Ogni chiave vede solo le proprie conversazioni; `daylex.ps1 key revoke "Studio Rossi"` la disattiva subito, e una nuova chiave con lo stesso nome ritrova i fascicoli.

Su un computer di sviluppo si può puntare a un altro server, in quest'ordine:

1. le variabili `PAPERAGENT_URL` e `PAPERAGENT_TOKEN`, se ne è impostata almeno una (senza `PAPERAGENT_URL` vale l'indirizzo pubblico);
2. altrimenti `server.json` con anche l'indirizzo, per esempio il token del server attraverso un tunnel SSH (`ssh -N -L 8787:127.0.0.1:8787 gpu`):

   ```json
   {"url": "http://127.0.0.1:8787", "token": "<API_TOKEN del server>"}
   ```

Se la chiave manca o la configurazione non è valida l'app **non** risponde con dati finti: la barra laterale mostra "Agente non collegato" in rosso e le impostazioni dicono cosa manca. Se Daylex è spento sul server, l'app riceve "Il servizio non è attivo in questo momento".

## Variabili d'ambiente

| Variabile | Effetto |
|---|---|
| `PAPERAGENT_URL`, `PAPERAGENT_TOKEN` | Indirizzo e token del server, al posto di `server.json`. |
| `PAPERAGENT_MOCK=1` | Usa l'agente finto locale (demo e sviluppo dell'interfaccia, senza server). |
| `PAPERAGENT_DATA` | Cartella dei dati locali al posto di quella del sistema. |
| `PAPERAGENT_LIVE=1` | Abilita `test/live_agent_test.dart` contro il server configurato. |

## Dati locali

I riferimenti agli allegati nella chat sono link celesti: aprono la pagina citata nel pannello a destra,
senza cambiare l'atto in modifica. Un passaggio letterale viene evidenziato quando presente nella pagina.
Per i nuovi PDF il server conserva l'originale nello stesso fascicolo privato, con gli stessi limiti e scadenza.
Per gli allegati precedenti mostra il testo della pagina conservato, dichiarando che l'originale non è disponibile.
Le citazioni già salvate ricevono la stessa presentazione senza riscrivere la conversazione.

Progetti, chat e documenti sono salvati sul computer dell'avvocato, non sul server: `%APPDATA%\PaperAgent\data` su Windows, `~/Library/Application Support/PaperAgent/data` su macOS, `~/.local/share/paperagent/data` su Linux. Su macOS l'app non è più in sandbox (deve poter sostituire se stessa quando si aggiorna): al primo avvio `lib/core/platform/sandbox_migration.dart` copia i dati e `~/.paperagent` dal vecchio container `~/Library/Containers/com.daylex.paperAgent/Data`, senza toccarlo; per questo il bundle ID `com.daylex.paperAgent` non va cambiato. Formato, scelte e punti aperti sono in [ADR-0001](../docs/adr/ADR-0001-dati-locali.md).

## WhatsApp locale

Il client dispone dei tool `whatsapp_status`, `whatsapp_find_contact` e `whatsapp_send_message` per messaggi di testo e appuntamenti. In Impostazioni > WhatsApp si avvia il collegamento e si scansiona il QR da WhatsApp > Dispositivi collegati. Durante una richiesta dell'agente, il QR compare anche sopra la chat e il tool attende il login. I contatti vengono cercati prima dell'invio: un ID non restituito dalla ricerca locale è rifiutato.

Il bridge in `whatsapp_bridge/` usa Node e whatsapp-web.js; `npm ci --omit=dev --ignore-scripts` installa le dipendenze. Su Windows usa Chrome o Edge installato; su macOS usa Chrome. La sessione WhatsApp resta nel profilo locale (`Daylex/WhatsApp`), fuori dal fascicolo del server. `release.py publish windows` include bridge, dipendenze e Node nell'archivio; `build_macos.sh` li include nel bundle. È un client WhatsApp non ufficiale e la compatibilità può cambiare con WhatsApp Web.

## Aggiornamenti automatici

Ogni app installata controlla ogni mezz'ora (e da Impostazioni > Aggiornamenti > Controlla ora) il manifesto
firmato su `https://PUBLIC_HOST/updates/<windows|macos>.json`, scarica in background lo zip della nuova
versione, ne verifica la firma Ed25519 e lo SHA-256, poi mostra in basso a sinistra il pulsante blu
"Aggiorna l'app": l'avvocato conferma, il lavoro viene salvato, l'app si chiude, si sostituisce e si riapre.
Conta solo il numero di build (`version: X.Y.Z+BUILD` in `pubspec.yaml`).

Pubblicare una versione (dal PC con la chiave `~/.daylex/release-signing.pem`, da `paper_agent_server`):

1. alza BUILD in `pubspec.yaml` (e la versione, se serve);
2. Windows: `flutter build windows --release`, poi `python scripts/release.py publish windows --notes "..."`;
3. Mac: sul Mac `bash build_macos.sh` (scrive anche `dist/daylex-macos-X.Y.Z-bBUILD.zip`), copia lo zip qui e
   `python scripts/release.py publish macos <zip> --notes "..."`.

Le app che già consultano il canale corrente ricevono la versione entro mezz'ora. Dopo un cambio del
dominio del canale, le installazioni precedenti richiedono la nuova build manualmente: non possono
raggiungere il vecchio manifesto. Se la nuova build continua a usare un indirizzo salvato in
`server.json`, aprire **Impostazioni → Agente → Connessione Daylex → Ripristina**: la chiave viene mantenuta.
Su postazioni gestite, aggiornare invece `PAPERAGENT_URL`. Verificare poi la connessione con una chiave valida.
La chiave di firma va copiata offline: senza, ogni computer richiede di nuovo
un'installazione manuale con una chiave nuova (`release.py keygen --force`).

## Sviluppo

```
flutter analyze
flutter test                                   # nei test l'agente è finto e non si scrive su disco
$env:PAPERAGENT_LIVE=1; flutter test test/live_agent_test.dart   # contro il server vero
```

I file `*.g.dart` del protocollo (`lib/features/agent/domain/`) sono generati da `paper_agent_server/scripts/gen_dart.py`: si modifica `protocol.py` / `tools.py` sul server e si rigenera, mai a mano.
