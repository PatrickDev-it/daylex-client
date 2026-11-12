# ADR 008 — Verifica linguistica e visiva legata alla revisione, con controllo obbligatorio dell'export

## Status
Accepted — 2026-11-04. Attua parte di RFC018; non certifica italiano perfetto.

## Context
L'utente richiede controlli alla creazione, ad ogni modifica e prima dell'export.
LanguageTool6.6 rileva 3/7 errori diagnostici e suggerisce riflettuto per rilettuto.
Su9 DOCX,394 passaggi,428 rilievi preliminari includono falsi positivi su a seguito e Salerno.
Un blocco indiscriminato irrigidirebbe il modello. Grammatica,verità giuridica e fedeltà PDF sono distinte.

## Decision
Motore locale versionato,CPU200%,nessun invio esterno o riscrittura automatica.
Servizio autenticato per testo e PDF: hash e rilievi appartengono alla versione controllata.
Il server verifica le scritture; i rilievi linguistici conservano la bozza modificabile.
Il commit del workspace avvia la verifica anche per modifiche consecutive prima del frameUI.
La preview controlla testo e rendering; l'export ripete la verifica sui byte da salvare.
Verifica incompleta o difetti PDF impediscono l'export; nessuna conferma li aggira.
Rilievi linguistici rilevanti richiedono correzione o conferma del singolo passo in quella revisione.
Citazioni,dati originali,nomi propri e preferenze stilistiche restano segnalazioni conservative.
La conferma non autorizza testi modificati. Ogni export verifica la versione corrente.
Il gate dell'export locale richiede l'app aggiornata; l'API resta compatibile.

## Consequences
Nessuna inferenza aggiuntiva27B/Gemma; il motoreCPU aggiunge latenza.
Cache8192passaggi/16MiB,codaHTTP client seriale,API6richieste/2perutente.
PDF:numero pagine,testo,glyph fuori pagina e passaggi invisibili; nessuna comprensione semantica.
Correzioni nel normale editor con storia; originali caricati inalterati.
Aperti:copertura italiana,lessico giuridico curato,benchmark indipendente,verifica della chat.
Non attivare correzioni automatiche o revisoriLLM generali sulla sola base di queste prove.
