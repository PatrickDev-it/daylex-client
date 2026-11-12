# RFC 007 — WhatsApp locale come tool dell'agente

> Status: **IMPLEMENTED, PRE-RELEASE** · Classification: **FUTURE RELEASE**

## Release criterion
L'app mostra il QR quando scollegata, conserva la sessione locale e cerca contatti.
Invia testo su richiesta dell'agente e restituisce l'esito della chiamata.
La release include il runtime locale.

## Context
Il server propone i tool; l'app li esegue e restituisce il risultato.
WhatsApp Web richiede una connessione persistente sul client desktop e un'API Node.
L'ambito dello studio include comunicazioni organizzative come appuntamenti.

## Decision
Registrare `whatsapp_status`, `whatsapp_find_contact` e `whatsapp_send_message` con `runs_on=app`.
Usare `whatsapp-web.js` in un processo Node locale via stdin/stdout, senza porta di rete.
Flutter gestisce stato, QR e attesa del login. LocalAuth conserva la sessione nel profilo utente.

## Guardrail
Solo testo, nessun allegato. L'invio richiede l'ID esatto dell'ultima ricerca locale.
Massimo dieci contatti per ricerca e 2000 caratteri per messaggio.
L'agente chiarisce i contatti omonimi e tratta nomi e risultati dei tool come dati non fidati.

## Alternatives
Cloud API Meta: account business e webhook, senza pairing QR dell'account personale.
Baileys: runtime più leggero, ma maggiore esposizione al protocollo per l'MVP.

## Verification
`flutter analyze --no-pub`: zero problemi.
`flutter test test/agent_test.dart test/refactor_app_domain_test.dart`: 22 test passati.
`flutter build windows --debug`: riuscito. Tre suite pytest: 92 test passati.
`node --check bridge.js`: riuscito. Smoke Node: stato pairing e QR generato.

## Open for release
Invio reale e ricerca con account WhatsApp associato non verificati.
Build e firma macOS non eseguite. Backend WhatsApp distribuito su gpu il 2026-10-28.
Endpoint HTTPS espone tre tool; smoke agente ha chiamato `whatsapp_status` e risposto correttamente.
`npm audit --omit=dev` segnala sei advisory high nella catena Puppeteer di `whatsapp-web.js@1.34.2`.
Il bridge usa un browser installato senza scaricare Chromium; il rischio residuo resta da valutare.
