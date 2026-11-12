# ADR 017 — Ricerca guidata Q3 abilitata, evidenze complete e produzione sotto blocco

## Decisione
LEGAL_QUERY_PLANNING=on; SEMANTIC_AUDIT_MODE=off; API/LLM restano sotto blocco persistente. Solo Q3 originale sul dedicato.
Attivazione tecnica del recupero, non certificazione giuridica. Diagnosi e criteri sono conservati in RFC035.
Campionatore da read_in_sources: frasi/fonti complete entro48k caratteri e controllo effettivo dei token.
Fusione: otto risultati originali, tre per riscrittura RRF, massimo sei indizi canonici, venti candidati finali.
Data storica e art. abbreviato instradati correttamente; date identificative verificate nell’URN, mai equiparate a scadenze.

## Prove, limiti e ripristino
Cinque atti/324 articoli aggiunti;127atti,21388articoli,5099pronunce,211osservazioni storiche, dati precedenti conservati.
Tredici assenze recuperate con gli stessi piani: causa dati isolata dal modello.
V2 paritaria96/96; localizzatori separati96/96; regressione128/132 contro130/132, due nuove mancanze documentate.
Due esempi per32aree/16settori; estratti e sviluppo revisionato non equivalgono a gold professionale.
Causale576richieste: completo189/192 e minimo188/192, tre falsi assensi ciascuno; zero errori HTTP.
Nessuna quota attribuibile al traffico reale o prova causale contro la quantizzazione.
Quattro utenti: quattroflussi62,6–109s,13682MiBpicco, zero errori finali dopo correzioni riprodotte.
749Windows/19skip,149Linux,Ruff;44verifichefinali; apply→rollback→apply riuscito.
Root /srv/paperagent/experiments/diagnosis-20261105; source-release e release-backup; release.py rollback mantiene hold.
Nessun laboratorio residuo o protezione needrestart; CPU retrieval sano, API pubblica intenzionalmente spenta.
Rapporto docs/diagnosi-q3-2026-11-05/STATO.txt contiene hash, generazione, provenienze e tentativi preservati.
Restano revisione professionale, qualifica semantica, copertura storica estesa e carico prolungato.
