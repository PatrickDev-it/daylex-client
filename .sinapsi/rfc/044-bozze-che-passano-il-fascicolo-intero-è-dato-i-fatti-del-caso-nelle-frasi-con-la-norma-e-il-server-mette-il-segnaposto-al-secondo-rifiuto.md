# RFC 044 — Bozze che passano: il fascicolo intero è dato, i fatti del caso nelle frasi con la norma, e il server mette il segnaposto al secondo rifiuto

> Status: **ACCEPTED — in produzione dal 2026-11-14 05:33 UTC** (sorgente 5218a0408e21, commit 080cddf, tag
> `server-deployed-5218a0408e21`) · Classification: **LTS REQUIRED** · rilascia anche rfc/043 (filtro a turni citati, f8e9303)

## Release criterion
Comportamento osservabile sulla suite di continuità (`evals/continuity.py`, 25 casi × 3 ripetizioni, istanza separata,
produzione in manutenzione), contro la partenza 064a9c87a693:
- meno esecuzioni di redazione bloccate (stuck / limite di passi) e più richieste implicite che diventano un atto;
- 0 regressioni su controlli e cambi di argomento;
- nessun valore inventato che passa: un importo o una data che nessuno ha dato resta rifiutato o diventa segnaposto.

## Context
Produzione dal 10-11: 36% delle esecuzioni di redazione finisce stuck o al limite di passi; anche quelle riuscite
impiegano 15-29 min con 4-10 riscritture intere (ogni rifiuto di create_document chiede il documento completo).
Circa il 90% dei blocchi viene dai controlli FACTS (`checks.invented`) e PROVENANCE (`provenance.validate_claims`),
che non hanno budget. I testi dei rifiuti (log diagnostico solo eval, suite sintetica) mostrano tre falsi positivi:
1. **valori del caso fuori dai passi consegnati**: il run vede una selezione del fascicolo; un importo o una data
   scritti in una pagina non selezionata risultano "senza riscontro";
2. **fatti del caso nelle frasi che citano la norma**: "con email del [data], nei termini dell'art. 1667 c.c." → la
   data viene trattata come dato normativo e cercata nella legge;
3. **pagine citate col numero di produzione**: "[doc. 1, p. 1]" non risolve (si cercava il nome del file).
Dopo il rifiuto il modello rimanda spesso lo stesso valore: il ciclo si chiude solo col limite di passi.

## Proposal (branch `rfc044-drafts-through`: 631c126 + 080cddf, sopra rfc/043 f8e9303 + debaca3)
1. `provenance.CaseFile`: il fascicolo intero (precedenti di altri giudizi esclusi), letto pigramente e una sola
   volta, nel thread del primo controllo a cui manca un valore. Costruito all'avvio del run (`runs.execute`).
2. `provenance.is_given`: una sola regola per data e importo, usata da `checks.invented` e `_values_missing`.
   Un valore che la frase attribuisce alla norma può stare nella norma; un valore del caso resta del caso anche
   accanto a una norma; mai il contrario (una cifra solo della legge non è un fatto del caso).
3. `validate_claims`: "[doc. N, p. M]" trova la pagina M del documento prodotto N (`production_number`). Una
   pagina sbagliata resta un errore: il percorso citato non consulta il fascicolo intero.
4. `checks.resent_unfounded`: un valore già rifiutato da FACTS e rimandato uguale diventa `[importo]`/`[data]` sul
   server, con nota al modello, invece di una nuova riscrittura completa. Il valore inventato non entra comunque.
5. `Plan.case_facts` sostituisce tre copie di "case_evidence se ci sono precedenti, altrimenti evidence".
6. Passo 4 (080cddf, misurato a parte): `hooks._in_writing` — se l'avvocato chiede il lavoro per iscritto
   (`intents.asks_in_writing`: imperativi, mai una domanda) e la risposta argomenta in chat senza scrivere nulla,
   un passo in più, una volta, crea il documento. Non giudica mai una risposta ancora in scrittura (rfc/040).
   Sui prompt della suite scatta solo sulle richieste "act" (mai su domande o cambi di argomento).

## Results
Suite completa, 3 ripetizioni, 3 esecuzioni in parallelo (notti 12-13 e 13-14 novembre):

| codice | implicite | controlli | cambi | p90 per caso |
|---|---|---|---|---|
| 064a (partenza) | 15/30 | 29/30 | 15/15 | 879 s |
| f8e9303 (rfc/043, 2 rip.) | 15/20 | 20/20 | 10/10 | 1223 s |
| 631c126 (rfc/044) | 26/30 | 26/30 | 15/15 | 529 s |
| 080cddf (+ passo 4) | **29/30** | 26/30 | 15/15 | 728 s |

Log delle esecuzioni (redazione): partenza 14/28 completate, 14 stuck/limite, rifiuti provenance 44 e facts 29,
passi p50 8,5, durata p50 727 s → 080cddf 29/35 completate, 6 stuck/limite, provenance 35 e facts 2, passi p50 5,
durata p50 498 s. Il passo 4 è scattato 3 volte su 75.

**Controlli.** I persi sono tutti richieste esplicite di redazione (A_c3, B_c3, F_c2): il modello chiede dati o
discute la tesi invece di scrivere, due volte già al primo passo (input identico al codice vecchio). A/B nella stessa
notte, 4 ripetizioni dei tre controlli: 064a 10/12, f8e9303+debaca3 10/12, 080cddf 11/12 → variabilità del modello,
non effetto del codice.

**Latenza a utente singolo** (12 casi di sola risposta, in sequenza, stessa istanza): 064a 12/12, totale 573 s,
primo testo p50 16,8 s, filtro p50 ~2,4 s; 080cddf 12/12, totale 599 s (+4,5%), primo testo p50 12,7 s, filtro
p50 ~2,9 s. Sotto carico il filtro sale da 4,0 a 5,6 s p50, con 2 attese al tetto di 25 s su 75 (la richiesta
passa comunque, senza turni citati).

Test: 842 passati; 7 falliti preesistenti (file Dart generati assenti nel worktree, test_operations_api), identici
sul codice vecchio.

## Alternatives
- **Budget sui controlli FACTS/PROVENANCE** (dopo N rifiuti si lascia passare): un valore inventato entrerebbe
  nell'atto. Scartata: il segnaposto al secondo rifiuto chiude il ciclo senza far passare il dato.
- **Passare tutto il fascicolo nel messaggio**: non entra nello slot (32k) e rallenta ogni passo.
- **Correggere `_LAW_WORDS`** (`\bartt?\.\b` non riconosce "art. 1667"): renderebbe più frasi "normative" e
  quindi più rifiuti; la regola `is_given` rende la classificazione irrilevante per i valori del caso.
- **Regola nel prompt "agisci di default"** al posto del passo 4: non deterministica; il passo 4 scatta solo
  dove il fallimento è osservabile.

## Decision
Rilasciato 080cddf (rfc/043 f8e9303 + debaca3 + rfc/044 + passo 4) il 2026-11-14 alle 05:33 UTC, in manutenzione,
con `deploy/rollout-api.sh` (activeRuns 0, solo paperagent-api; paperagent-llm non toccato). Ritorno indietro:
`/opt/paperagent/api-backups/paperagent_server.20261114T053259Z` (064a9c87a693, b4cb1dc).

## Consequences
- Un solo posto per la regola "dato o inventato" (`is_given`) e uno per il fascicolo del run (`RunState.case_file`).
- Lettura del fascicolo intero solo quando un valore manca dai passi: nessun costo sulle bozze che passano già.
- Il diagnostico dei testi di rifiuto resta solo sull'istanza eval (mai in produzione: contiene testo del caso).
- `master` del repository radice non contiene ancora 080cddf: va fatto il merge subtree in `paper_agent_server/`
  insieme a bc234f9 (modifiche locali mai rilasciate), con i conflitti risolti e la suite rifatta se cambia codice.
- Aperti:
  - il controllo `anchors` chiede di identificare la sentenza impugnata con un importo (la provvisionale) e rifiuta
    3 volte atti interi: guida i casi penali al limite di passi (fino a 48 min sotto carico);
  - `_LAW_WORDS` (vedi sopra);
  - la risposta in chat bloccata dal controllo di provenienza (STUCK "UNVERIFIED_REFERENCES") ora legge lo stesso
    fascicolo, ma non ha un segnaposto automatico;
  - le richieste esplicite di redazione a cui il modello risponde chiedendo dati (circa 1 su 6, anche su 064a).
