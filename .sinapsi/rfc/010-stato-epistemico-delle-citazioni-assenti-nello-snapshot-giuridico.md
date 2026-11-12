# RFC 010 — Stato epistemico delle citazioni assenti nello snapshot giuridico

> Status: IMPLEMENTED 2026-11-02 · Classification: LTS CRITICAL

## Problema
Il database distribuito, costruito il 2026-09-25, non aveva la tabella `gaps`.
Il router interpretava l'assenza di un articolo o una pronuncia come prova di inesistenza.
Uno snapshot incompleto o datato non può sostenere questa conclusione.

## Evidenza
`Library.unknown` ritornava `False` se `gaps` mancava.
`router.verification`, `search` e `audit` potevano dichiarare «NON ESISTE».
Il vecchio DB aveva 111 atti, 18.509 articoli e 5.081 pronunce, senza `gaps`.

## Decisione
La presenza di una riga è verificabile; l'assenza è «non verificata nelle fonti disponibili».
L'audit continua a respingere nuove citazioni non verificabili e indica verifica manuale.
Le lacune registrate restano dati diagnostici della costruzione.

## Distribuzione
Il GET della collezione Normattiva non invia più Content-Type JSON; un 409 articolo è ritentato,
e solo 404 significa articolo assente.
Snapshot nuovo costruito 2026-11-01T23:02:52Z: 111 atti, 18.512 articoli,
5.099 pronunce, 0 lacune; tre hash sorgente verificati.
Bias linguistico rigenerato sul medesimo modello e corpus.
`legal.verify` controlla integrità, schema, conteggi, FTS, data e hash prima di installare.
Il DB e il bias precedenti sono conservati per rollback.
`/health` espone `legalBuiltAt`.

## Verifica
Test Python e Ruff locali verdi; validatore remoto rifiuta il DB legacy senza `gaps`
e accetta il nuovo DB con tre hash verificati.
Due scenari reali sull'agente: 2/2, 12/12 controlli.
Il formato SQLite delle tabelle esistenti e il protocollo client restano compatibili.
