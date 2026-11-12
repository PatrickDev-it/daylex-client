# ADR 018 — Accesso desktop protetto e supervisione separata dai documenti

Stato: adottata localmente; qualifica distributiva aperta in RFC036.

## Decisione
Credenziali e segreto di installazione nel Credential Manager Windows o Keychain macOS, tramite bridge nativo desktop.
Migrazione verificata prima di rimuovere il token JSON; nessun ripiego in chiaro. Il plugin alternativo richiedeva ATL.
Server: claim transazionale tra hash chiave e dispositivo; nessuna attestazione hardware contro copia di entrambi i segreti.
SQLite operativo separato dai documenti: presenza, richieste, revoche, manutenzione. Contratto Python genera costanti Dart.
ADMIN_TOKEN distinto dal token operatore; informativa obbligatoria e testo inviato raccolto solo se abilitato.
Presenza ogni 30s, scadenza 90s, console ogni 5s. Nessuna raccolta di digitazione, bozze o allegati nelle analitiche.
LocalStore resta v1; lock OS contro istanze concorrenti e chiusura con scelta esplicita se il salvataggio fallisce.
Updater Ed25519 esistente: ricontrollo SHA256 al click e nello script, avvio confermato, backup e rollback.
Windows usa pipe: detached non eseguiva PowerShell nel collaudo. PSModulePath isolato risolve moduli ereditati incompatibili.
Cancellare la chiusura termina il processo updater in attesa.

## Conseguenze e prove
Build Windows, vault nativo e installer reale verificati con fixture isolate, manomissione, rollback e cancellazione.
Regressioni Flutter su dati, stato servizio e testo al 200%; server su claim concorrenti, admin, retention e streaming.
macOS ha pipeline Developer ID/notarytool; build ed esecuzione su Mac restano da qualificare.
Documenti JSON non cifrati: il vault protegge le credenziali. Enforcement globale richiede prima il nuovo client.
Produzione e GPU restano ferme; nessuna pubblicazione implicita. Dettagli e comandi nel rapporto RFC036.
