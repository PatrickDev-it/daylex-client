# RFC 011 — Verifica deterministica degli importi in lettere negli atti

> Status: IMPLEMENTED · Classification: LTS CRITICAL

## Problema
Le diffide live riportavano 18.450,00 € in cifre e 18.455 o 18.452 in lettere.
Il primo controllo eval accettava il prefisso «cinquanta» di «cinquantadue».
Le forme osservate includevano parentesi, «ovvero», «euro/00» e «/00».

## Decisione
`moneywords.inconsistent_money_words` confronta la cifra euro con le parole vicine.
Il parser genera la grafia italiana canonica sotto un miliardo di euro.
Controlla centesimi come /00, euro/00 ed euro e 00/100.
Un mismatch blocca la chiamata che scrive testo e mostra la grafia corretta.
Il blocco non ha budget: un testo noto errato non raggiunge l'app.
Il controllo sulla risposta finale richiede una correzione aggiuntiva una volta.
Non modifica silenziosamente importi o documenti.

## Verifica
`python -m pytest -q`: 382 passed; `python -m ruff check .`: passed.
Eval senza controllo: 1/3 diffide, 43/45 controlli, due totali in lettere errati.
Eval con primo controllo: falsi verdi e una bozza bloccata; il risultato ha guidato l'estensione.
Eval con parser completo: 3/3 diffide, 51/51 controlli.
Ultima guida citazioni distribuita: 1/1 diffida, 17/17 controlli.

## Limiti
Il controllo riguarda una cifra euro e una forma in lettere vicina;
non sostituisce la revisione professionale dell'atto.
La risposta finale riceve una sola ulteriore revisione automatica.
Un rifiuto ripetuto può impedire la creazione del documento, preferibile a salvarne uno con importi incoerenti.
