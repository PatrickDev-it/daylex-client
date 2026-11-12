# RFC 027 — Registro fonti ufficiali e acquisizione persistente con pubblicazione atomica

> Status: **ACCEPTED AND DEPLOYED** · Classification: **LTS REQUIRED** · ADR011

## Release criterion
T02/T04 nel perimetro acquisizione normativa: fonti ammesse, job riprendibili, generazioni atomiche verificabili e rollback.

## Context
Builder precedente senza checkpoint, policy dichiarate ma non applicate;19target su8atti assenti,5UE senzaadapter.
Utente richiede parità fra materie/settori, priorità API e nessuna compatibilità con app beta.

## Decision
Registro unico in registry.py: endpoint, riuso/attribuzione, quota ignota distinta dal limite client, temporalità.
Unknown source rifiutata in verify e Library; training non qualificato e non implicito nell'indicizzazione.
Jobs SQLite/WAL/FULL, writer lock OS, originali immutabili con hash e checkpoint delle fasi di acquisizione.
Recovery di running dopo crash; retry persistente con Retry-After; fallimenti permanenti separati da ready.
Normattiva export intero con richiestaExport=V e parametriRicerca.vigenza; data/atto verificati nel risultato.
CELLAR metadati/versioni e manifestazioni italiane Formex/XHTML; mai mirror non ufficiali.
Builder isolato, verify prima del commit; stesso SQLite possiede indice/manifest e viene sostituito atomicamente.
Generazioni conservate, incremento preserva atti precedenti; rollback non elimina originali.
CLI batch esterna al percorso API; API riaperta con restart controllato dopo pubblicazione.

## Findings
Parametro documentato da solo produceva ORIGINALE_V0; protocollo corrente confermato dal client ufficiale e risultato.
num_key collassava suffissi oltre decies e sottoparti decimali: corrette identità e grammatica comune.
AKN può collocare testo operativo in heading: conservato quando contiene il primo comma numerato.
CELLAR metadati Formex possono esistere senza datastream: acquisizione XHTML ufficiale per AI Act/NIS2.
Nessuna equivalenza fra fetched_at e vigenza; gli extra legacy ora hanno vigenza ignota esplicita.

## Verification and release
593testpassati,24dedicati;Ruffpulito. Crash reale os._exit(23), ripresa, lock concorrente,corruzione,publish,rollback.
Incrementale verificato anche partendo da una generazione già estesa; fonti e contenuti preesistenti conservati.
APIa4f880c472bb,70file host identici;corpus122atti21064articoli5099pronunce;11jobready.
Generationc8b82bb838ec592311f6796042ff70a18a4ccb864374727c1e9585dfee70a653.
SHAindice8208d69b0bbbd273abb207690c53cc529c2434a9352c528ba4469e488fb90d66.
Rollbackoriginale8e192a664c539bf2e3f570cb826a35dde5d621d9a7e994a94d037eec4af4287a.
Statehost/opt/paperagent/ingestion/t02-20261104;backupAPI/opt/paperagent/api-backups/paperagent_server.20261104T144506Z.
Publish ripetuto changed=false;ready jobs non effettuano nuove acquisizioni/tentativi;lookup mirati6passano.
Benchmark132query identiche:Recall37.1212→45.4545%,MRR.259361→.289286,nDCG.286873→.329321.
Macro47categorie37.6486→46.7621%;11migliorano0peggiorano;targetpresenti132/132;72zero-recall.
Host/locale stessoSHA e graduatorie. Disponibilità baseline108→106 corretta:2undecies/2quaterdecies erano letti come2.
Rapporto docs/IMPLEMENTAZIONE-T02-T04-2026-11-04.txt e bundle docs/t02-t04-2026-11-04/.

## Scope and follow-ups
Copertura universale ignota; dataset/benchmark non certificano correttezza giuridica e non sono RAG end-to-end.
T03 multivigenza/adempimenti, T05hybrid/rerank e T06claim-span rimangono aperti.
Queue privata fascicoli distinta/nonpersistente;bootstraplegacy non sostituito da aggiornamento universale automatico.
Nessun timer, training, cambio modello o app. Fonti legacy importate conservano ricevute/date mancanti esplicite.
