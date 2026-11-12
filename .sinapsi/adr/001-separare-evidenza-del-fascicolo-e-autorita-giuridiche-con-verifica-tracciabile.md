# ADR 001 — Separare evidenza del fascicolo e autorità giuridiche con verifica tracciabile

## Status
accepted (implementazione locale P0; rilascio live in attesa di benchmark)

## Context
`read_in_sources` perdeva la provenienza: un importo della Library
poteva passare come fatto di fattura. Il prompt già separa fascicolo e norme,
ma i controlli server non conservavano quel confine. RFC 012 documenta alternative e criteri.

## Decision
Le consultazioni entrano nello stato come `Evidence` immutabili e tipizzate.
L'evidenza fattuale esclude i precedenti di altri processi; il testo completo resta
disponibile ai controlli preesistenti sulle citazioni. `validate_claims` è condiviso
da gate delle scritture e hook della risposta finale. Controlla riferimenti,
pagine, quote e valori esatti; `TRACEABLE` indica tracciabilità, non verità semantica.

## Consequences
Nessun cambio del protocollo client o dei dati persistiti. Le pagine citate sono
lette una volta per run, fuori dall'event loop. Il controllo resta limitato a
errori dimostrabili: parafrasi e conflitti semantici richiedono una fase ulteriore.
La verifica locale è verde (394 test, Ruff); l'A/B generativo live è ancora aperto.
