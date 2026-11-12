# ADR 009 — Provenienza e commit verificabili delle API
> Stato: ACCEPTED — attua Fase 0 RFC025; priorità utente alle API, senza vincolo client beta.

## Decisione
La citazione letterale richiede la sequenza normalizzata completa; recupero OCR separato e testo originale.
Dispatcher conserva pagina e documento prima della resa in doc. N; il gate verifica questa rappresentazione.
Voce del precedente separata dal localizzatore; Evidence conserva entrambi.
Risposte length attraversano gli invarianti e terminano partial; campi narrativi dell'analisi verificati per cifre/date.
Somme e differenze dichiarate come saldo/residuo sono inferenze aritmetiche, non fatti letterali della fattura.
Il budget strutturato conta system, messaggi, schema e output; tokenizer usa cache LRU256 di hash/conteggi.
Cache matrice legata a richiesta, coordinate, prompt/schema, modello configurato e build.
Ogni estrazione ha lease persistente revocabile; un commit tardivo non ricrea fascicoli cancellati.
Snapshot FTS accettato solo dopo integrity-check con confronto al contenuto esterno.
Rollout normalizza permessi e controlla fingerprint live: un HTTP200 di una vecchia distribuzione non basta.

## Evidenza e conseguenze
549test passano;21nuovi casi:20fallivano sul backup. Falso blocco saldo riprodotto anche live.
25conteggi identici sul server:25→1RPC,4209token invariati; mediana warm6,96→0,012ms, non latenza end-to-end.
Smoke API saldo e negazione passano; pacchetto live66file uguale al workspace, source0ef64338baee.
Prove, diff, benchmark e backup: docs/phase0-qwen-rag-2026-11-04/.
Nessuna certificazione di entailment giuridico: revisione regimi, RAG temporale e training restano RFC025.
