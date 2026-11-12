# ADR 011 — Registro fonti vincolante e generazioni legali atomiche con acquisizione persistente

Status: **ACCEPTED AND DEPLOYED** · 2026-11-04 · RFC027 · T02/T04, acquisizione normativa.

## Decision
registry.py possiede endpoint, diritti distinti, attribuzione e policy temporali.
Fonti sconosciute rifiutate da verify e Library; indicizzazione non autorizza training.
Job SQLite persistenti con lock OS, checkpoint immutabili/hash, retry e recovery dopo crash.
Normattiva: export intero, richiestaExport=V, verifica dell'identità/data ricevute.
CELLAR: metadati ufficiali, versione consolidata disponibile entro la data richiesta, testo italiano.
Riutilizzati parser AKN/FTS; corretti suffissi composti/decimali e corpi collocati in heading.
Una generazione include indice/manifest; pubblicazione atomica/idempotente, rollback senza cancellazioni.
Incrementale conserva gli atti già acquisiti; restart controllato dei lettori dopo il commit.
Acquisizione distinta da vigenza; multivigenza/adempimenti completi restano T03.
Queue dei fascicoli e bootstrap legacy non qualificati come persistenti da questa decisione.
Nessuna autorizzazione implicita a training, acquisti o refresh periodici.

## Evidence and consequences
Prima verify accettava source=random-blog; ora bloccata anche a runtime.
593testpassati;24dedicati includono crash,writerconcorrenti,corruzione,rollback/incrementale;Ruffpulito.
70sorgenti host identici;APIa4f880c472bb/healthverificati;corpus122atti21064articoli5099pronunce.
11jobready;publish ripetuto changed=false e nessuna nuova acquisizione.
Caucus132:Recall37.12→45.45%,macro47categorie37.65→46.76%,11migliorano0peggiorano.
Targetpresenti132/132;disponibilità precedente108→106 corretta per collisioni d'identità articolo.
72zero-recall;non RAGend-to-end,qualificazione giuridica o copertura universale.
Rapporto docs/IMPLEMENTAZIONE-T02-T04-2026-11-04.txt;bundle docs/t02-t04-2026-11-04/.
