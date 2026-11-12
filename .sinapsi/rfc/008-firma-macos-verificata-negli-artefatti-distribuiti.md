# RFC 008 — Firma macOS verificata negli artefatti distribuiti

> Status: **IMPLEMENTED, MAC VERIFICATION PENDING** · Classification: **NEXT RELEASE**

## Problem
Il precedente DMG è stato segnalato come “danneggiato” su un altro Mac.
La diagnosi citata dall'utente attribuisce il difetto a firme interne non coerenti.
Non abbiamo quel DMG né un Mac per riprodurre l'errore in questa sessione.

## Evidence
Lo script precedente firmava il binario Node e poi solo `Daylex.app`.
Non rifirmava esplicitamente `App.framework` né altri framework incorporati.
Controllava la build, ma non il bundle dentro il DMG o lo zip.
Il bridge era in una sottocartella di `Contents/MacOS`.
Apple richiede firma dall'interno verso l'esterno e sconsiglia `--deep` per firmare.
`--deep --strict` resta appropriato per verificare.

## Decision implemented
JS e dipendenze sono in `Contents/Resources/whatsapp_bridge`.
Il runtime Node è in `Contents/Helpers` e viene firmato senza entitlements.
Lo script firma framework e dylib, poi il helper, infine l'app con i suoi entitlements.
Verifica bundle costruito, bundle montato dal DMG e bundle estratto dallo zip.
Se fallisce, esce non zero e rimuove DMG e zip non verificati.
Stampa nuovi SHA-256 solo dopo la verifica.
Il publisher rifiuta zip senza firma esterna, bridge, helper o con CRC errato.

## Rejected
Rifirmare solo l'app esterna non ripara una firma interna alterata.
Usare `codesign --deep --force` per firmare applica opzioni uguali a codice differente.
Rimuovere la quarantena sul Mac destinatario non corregge una firma non valida.

## Proof obtained
`bash -n paper_agent/build_macos.sh` con Git Bash: exit 0.
`flutter analyze --no-pub`: zero problemi.
`flutter build windows --debug`: riuscito.
Test del publisher: 2 passati, incluso rifiuto del runtime assente.

## Release gate
Su Mac eseguire lo script e controllare l'output di `codesign --verify --deep --strict`.
Confrontare gli SHA-256 dopo il trasferimento e provare l'installazione su un altro Mac.
Firma ad hoc non equivale a Developer ID e notarizzazione.
Nessun DMG nuovo è stato creato in questa sessione Windows.
