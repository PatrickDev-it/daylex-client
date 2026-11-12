# RFC 029 — Consolidamento T03/T06/T05

Stato: implementazione autorizzata; revisione professionale rinviata dall'utente.

## Problema ed evidenza
Il corpus corrente contiene122atti/21064articoli; Caucus132query ha Recall@8=45,45% e72zero-recall.
T03 risolve osservazioni storiche ma non prova applicabilità universale; T06 conserva hash senza resolver di passaggi completo.
T05 ha FTS/BM25; manca un contratto comune con dense, fusione e reranking misurabili.

## Decisione proposta
Un solo contratto RetrievalProvider per candidati autorizzati, identità/versione, span, score per ramo e degradazione esplicita.
Ricerca pubblica e privata condividono contratto/ranking; indici e autorizzazioni restano separati.
Filtri di ambito, documenti rimossi e data precedono selezione/ranking/cache. Nessuna ricerca privata fuori sessione.
Runtime CPU locale opzionale ONNX Runtime+tokenizers+numpy; pesi ufficiali E5small e mMarcoMiniLM con revisioni, licenze eSHA registrati.
Nessuna modifica Qwen/GPU/training. Installazione isolata, limite thread/batch/queue, fallback FTS dichiarato.
Confrontare BM25,dense,RRF,rerank sul corpus esistente senza usare target come query; nessuna promozione senza evidenza.
Contratto EvidencePack riusa Evidence: originale, testo/versione, unità e offset Unicode, voce, ambito e citazioni risolvibili.
Hash e citazione letterale sono verifiche strutturali; entailment resta un verdetto separato, mai dedotto dal ranking.
La verifica temporale resta unica in legal.temporal; vigenza testuale, applicabilità e transitorio restano distinti.
Adempimenti riusano i riferimenti risolvibili; nessuna scadenza vincolante con presupposti ignoti.

## Alternative escluse
Embedding globale dei fascicoli: isolamento insufficiente. GPU condivisa conQwen: contesa senza misura.
Solo LLMjudge: non dimostra provenienza. Dichiarare gold i test sintetici: non dimostra correttezza giuridica.
Espandere storico con date inventate: osservazione incompleta non autorizza intervalli non attestati.

## Verificatori e rilascio
Test negativi: hash/span/versione alterati, fonte/voce sbagliata, rimozione, cross-sessione, data senza copertura.
Ablation riproducibile, macro categorie e48domini con uguale peso; fixture sintetiche distinte dai casi esterni.
Misurare latenza, degrado e concorrenza; revisioni/pesi/corpus e output hash nel bundle.
Backup prima modifica; rollout atomico API con smoke e rollback; nessun cambio corpus senza verify.
Chiusura tecnica separata dalla qualificazione legale, esplicitamente rimandata dall'utente.
T07 catalogo specialistico e gold professionali restano fasi successive; non mascherarli come conclusi.

## Precisazioni implementative
Evidence record v2 distingue provided_text, extracted_page e article_text: gli offset di un frammento non diventano offset di pagina.
L'evento evidence porta la traccia dell'ultimo testo revisionato; non attribuisce qualificazione professionale alle risposte.
I nuovi provider applicano BM25 neutrale: nessun bonus per atto/materia; la baseline storica resta misurabile separatamente.
Il servizio CPU rifiuta proxy/redirect, limita payload/cache/thread e degrada esplicitamente su indisponibilità o indice non allineato.
La multivigenza conserva il corpus disponibile: ampliamento della copertura e qualificazione dei transitori sono attività successive.

## Esito
Consolidamento tecnico rilasciato come API f772a08e4056; decisione ADR013.
694test,1776controlli comuni paritari locale/host,288HTTP200 e4/4smoke con citazioni risolvibili.
Dense selezionato sul confronto BM25/dense/RRF/rerank: Recall@8 70,45%,Recall@20 83,33%.
Obiettivo Recall@20>=95% non raggiunto; qualificazione semantica/professionale e copertura normativa universale non concluse.
Evidenze e limiti nel rapporto docs/CONSOLIDAMENTO-T03-T06-T05-2026-11-04.txt e relativo bundle.
