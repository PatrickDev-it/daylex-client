# ADR 016 — Recupero guidato opzionale, storico ampliato e semantica non qualificata

Decisione: adottata il 5 novembre2026; implementazione RFC034.

## Decisione
Conservare il Q3 originale e aggiungere ricerca guidata opzionale, con fonti esclusivamente canoniche.
Pubblicare la generazione storica verificata con indice coordinato; nessuna sostituzione delle tabelle base.
Tenere LEGAL_QUERY_PLANNING disattivato per default fino alla qualifica cieca perdominio e al carico.
Mantenere SEMANTIC_AUDIT_MODE=off; V2 disponibile in osservazione, mai come approvazione automatica.
Scartare V3: meno errori formali e maggiore velocità non compensano il peggioramento sui casi complessi.
L'identità dinamica del servizio CPU deve essere autonoma dall'API, che resta bloccata spenta.

## Evidenze e conseguenze
Recall20:110/132→130/132; stessi target,20recuperi,zero regressioni; quesiti già visti, non qualifica uniforme.
Entro24000caratteri le fonti renderizzate conservano130/132; con5000 erano118/132.
Piano+recupero p50=2,61s,p95=4,00s; non tempo della risposta completa.
Storico23→211osservazioni,74articoli31atti;192richieste paritarie,4scoperte e6abrogate esplicite.
V2:115/130complessi e377/384paritari,6false_clear; criteri semantici non superati.
V3:112/130complessi con1false_clear;378/384paritari con5false_clear; tentativi conservati.
731test locali e130Linux PASS,Ruff PASS;3proveAPI PASS;29controlli finali PASS.
Installazione→ripristino→installazione verificata;hash corpus abc4b704dc202a6a3be67ba09287765e70ad231295ba57a9ce8a1730af08d5f7.
Nove servizi produzione/laboratorio inattivi,needrestart temporaneo rimosso,config_drift vuoto.
Necessari nuovi casi ciechi32aree/16settori,capacità/carico e revisione professionale prima della qualifica.
Artefatti:docs/recupero-normativo-2026-11-05/STATO.txt e final-verification.json.
