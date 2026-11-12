# ADR 013 — Recupero CPU e citazioni risolvibili

Stato: adottata 2026-11-04; RFC029, integra ADR010–012.
Utente: corpus disponibili ora, revisione professionale successiva.

## Decisione
RetrievalProvider comune BM25 neutrale/dense/RRF/rerank; scope/versione/score e degrado espliciti.
Indici e autorizzazioni separati prima del ranking/cache; nessun bonus per materia nei nuovi provider.
Runtime CPU locale isolato E5small/mMarcoMiniLM con revisioni/licenze/SHA fissati; default norme=dense,fascicoli=RRF.
Indice pubblicato immutabile, un writer, checkpoint e deduplicazione entro batch.
Evidence v2 distingue frammento/pagina/articolo; EvidencePack collega claim,voce,versione e offset Unicode.
Resolver verifica identità e passaggio; rendering conserva l'affermazione; entailment/applicabilità restano distinti.
Adempimenti riusano il resolver e mantengono presupposti espliciti ed esito condizionale.
Date di vigenza escluse dai dati operativi solo se coincidono con la versione verificata.
Audit semantico shadow rifiuta quote inventate; resta off e non qualificato.

## Evidenze e limiti
API f772a08e4056/79file;694test,1776controlli paritari32aree/16settori,288HTTP200,4/4smoke conID risolvibili.
Caucus132query: Recall@8 45,45→70,45%,MRR .2893→.4856,nDCG .3293→.5388;37migliorano,4regrediscono,91pari.
Rerank Recall@8 72,73% ma MRR/nDCG/Recall@20 e latenza peggiori di dense.
Recall@20 83,33%: target95% non raggiunto; nessuna qualificazione giuridica.
Lookup indicizzato,132ranking invariati; p95provider41,57ms; API52,58/90,09ms c1/c4,solo loopback breve.
Corpus invariato122atti/21064articoli/5099pronunce;23osservazioni/11articoli storici;Corte lessicale.
Backup API/env conservati, build ripetuto unchanged;nessun training o cambio Qwen.
Rapporto e prove: docs/CONSOLIDAMENTO-T03-T06-T05-2026-11-04.txt e relativo bundle.
