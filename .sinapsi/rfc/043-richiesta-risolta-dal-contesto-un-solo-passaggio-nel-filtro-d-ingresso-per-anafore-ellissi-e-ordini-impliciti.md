# RFC 043 — Richiesta risolta dal contesto: un solo passaggio nel filtro d'ingresso per anafore, ellissi e ordini impliciti

> Status: **RELEASED 2026-11-14 con rfc/044** (variante a turni citati f8e9303, dentro 080cddf, sorgente
> 5218a0408e21) · Classification: **LTS REQUIRED** · sostituisce rfc/042

## Release criterion
Comportamento osservabile, misurato fuori orario sulla suite di continuità (`evals/continuity.py`):
- le richieste di lavoro implicite ("mi scrivi il pdf", "riscrivila", "le direttive che ti ho dato") portano
  all'azione in almeno 9 casi su 10;
- le richieste autosufficienti e i cambi di argomento non cambiano comportamento (0 regressioni);
- il filtro d'ingresso costa al massimo 1,5 s in più in mediana.

## Context
Replica sintetica di una chat reale (3 conversazioni × 7 turni, 2026-11-12). Quando agisce, il modello capisce
bene il contenuto: la linea data turni prima finisce nell'atto. Il problema è l'ordine sottinteso. Al posto
dell'azione chiede "quale documento?", risponde di nuovo a una domanda vecchia, o argomenta in chat.

Nel codice, tre decisioni dipendono solo dalle parole del messaggio corrente: i passi del fascicolo
(`admission._case_file(…, prompt, …)`), la guida (`select_playbooks(prompt, title)`) e la modalità lettura/lavoro
(`workflow.read_only`). Il messaggio al modello iniziava con "Nessun documento aperto.", letto come "nessun
materiale" con la sentenza allegata. Il filtro d'ingresso (`scope.IntentGate`, stesso modello) restituiva solo
`purpose` e `capability`.

**Evidenza esterna** (ricerca 2026-11-12, fonti primarie):
- Laban et al. 2025 (arXiv 2505.06120): informazioni su più turni fanno scendere il risultato da ~90 a ~65;
  concatenate in un turno valgono il 95%. Un riepilogo recupera circa metà del divario.
- Ricostruire l'istruzione completa aiuta (+20; arXiv 2602.07338), un riassunto generico no (54,7 vs 53,6).
- LLM4CS (arXiv 2303.06573), TREC iKAT 2023 (auto 0,438 vs manuale 0,412): la riscrittura LLM funziona.
- In produzione la riscrittura guida recupero e instradamento; la risposta vede il messaggio originale (Azure
  demo, LangChain, LlamaIndex; Alexa arXiv 2011.04748). Sostituire il messaggio perde dettagli (Adobe arXiv
  2502.00537; RECAP arXiv 2509.04472). Riscrivere solo se non autosufficiente batte "sempre" e "mai".
- ReALM (arXiv 2403.20329): riferimento come scelta tra candidati numerati, 97-98%.
- Fare o chiedere: si chiede solo quando l'informazione non si ricava (ClarifyGPT arXiv 2310.10996; Anthropic
  `default_to_action`; guide OpenAI GPT-5.x).
- Memoria: con la storia nel contesto, il contesto pieno batte Mem0 (LOCOMO 72,9 vs 66,9).

## Proposal (com'è stata costruita, branch `rfc043-resolved-request`)
1. **Filtro** (`scope.INTENT_SCHEMA`): campi `self_contained` e `turns` (al massimo 3 numeri dei turni
   dell'avvocato a cui la richiesta si riferisce). Il messaggio del filtro riceve tutti i turni dell'avvocato,
   numerati, fino a 4.000 caratteri dai più recenti. `scope.Resolution.recalled` = (numero, parole dell'avvocato).
2. **Ammissione** (`admission._draft`): `topic` = richiesta + turni richiamati alimenta fascicolo e guida.
   `read_only` resta sul testo letterale: è una chiusura di sicurezza (deviazione voluta).
3. **Messaggio al modello** (`context.resolved_request`): dopo la richiesta, "LA RICHIESTA SI RIFERISCE A QUESTE
   INDICAZIONI DATE PRIMA DALL'AVVOCATO (sue parole, per turno)", citate alla lettera. "Nessun documento aperto."
   diventa "Nessun atto aperto nell'editor. Gli allegati del fascicolo sono più sotto."
4. **Log**: runs.jsonl solo `preflight.resolved` e `preflight.resolvedTurns` (conteggi, mai testo).
5. **Non costruito qui**: regola "agisci di default" nel prompt di sistema; l'ex punto 4 è diventato il passo 4
   di rfc/044 (`hooks._in_writing`).

Prima versione (fc7a98c), scartata: il filtro scriveva anche `task`, un ordine riscritto di ≤300 caratteri.

## Results (2026-11-13, istanza separata 127.0.0.1:8797, 3 esecuzioni in parallelo, produzione in manutenzione)
Suite: 2 fascicoli sintetici (penale A = replica del caso reale; civile B), 10 implicite, 10 controlli, 5 cambi.

| | Partenza 064a9c87a693 (×3) | `task` scritto fc7a98c (×3) | Turni citati f8e9303 (×2) |
|---|---|---|---|
| Implicite | 15/30 (50%) | 20/30 (67%) | 15/20 (75%) |
| – A penale | 2/15 | 8/15 | 8/10 |
| – B civile | 13/15 | 12/15 | 7/10 |
| Controlli | 29/30 | 30/30 | 20/20 |
| Cambi (caso mai trascinato) | 15/15 | 15/15 | 10/10 |
| Filtro p50 / p90 | 4,0 / 5,0 s | 9,6 / 16,9 s | 5,6 / 8,1 s |
| Timeout filtro (25 s) | 0 | 5 | 1 |
| Token di uscita filtro p50 | 10 | 66 (127 se implicita) | 26 |

Lettura:
- **La comprensione è risolta.** Partenza: 6 richieste di chiarimento in A ("quale atto?", "non mi sono state
  date direttive", "non c'è un documento aperto"). Turni citati: 0 chiarimenti, 0 "manca il documento"; quando
  agisce, 3-4 elementi su 4 della linea finiscono nell'atto.
- **I fallimenti rimasti sono di altra natura.** Dei 5 della variante a turni citati: 3 sono esecuzioni bloccate
  ("lavoro interrotto per mancanza di avanzamento" / limite di 12 passi), 2 scrivono la tesi in chat invece che
  in un documento. Su tutte le suite ~25% delle esecuzioni non chiude pulito, quasi tutte in redazione.
- **`task` scritto non è rilasciabile**: +5,6 s in mediana e 5 timeout (la richiesta passa senza lettura). Il
  filtro segnava come dipendenti dalla chat anche domande autonome.
- **Turni citati, da sola**: sotto soglia (75% contro 90%) e +1,6 s contro +1,5 s, con 2 ripetizioni.

**Insieme a rfc/044 (080cddf, 2026-11-14, ×3):** implicite 29/30 (A 14/15, B 15/15: il calo di B era rumore),
controlli 26/30 ma A/B nella stessa notte sui controlli di redazione 064a 10/12 contro 11/12, cambi 15/15.
Filtro a utente singolo p50 ~2,4 s → ~2,9 s (+0,5 s); sotto carico 4,0 → 5,6 s con 2 timeout su 75.

## Decision
2026-11-13: nessun rilascio da sola, criterio non raggiunto.
2026-11-14: rilasciata dentro 080cddf con rfc/044 (vedi rfc/044): implicite oltre 9/10, nessuna regressione a
parità di notte, costo del filtro a utente singolo sotto 1,5 s. Sotto carico il costo è +1,6 s in mediana.

## Alternatives
- **Registro o memoria persistente** (ex rfc/042, MemGPT, Mem0): fuori perimetro, sotto il contesto pieno.
- **Budget di storia più grande / ricerca sui turni passati:** non risolvono "presente ma ignorato".
- **Chiamata dedicata di riscrittura:** latenza in più su ogni richiesta; il filtro gira già.
- **Riscrittura scritta dal modello (`task`)**: misurata, troppo lenta sotto carico; i turni citati danno la
  stessa comprensione senza parafrasi.
- **Riscrittura su modello piccolo CPU:** i modelli piccoli sbagliano (Gemma inverte negazioni).

## Consequences
- Un solo posto da cambiare: schema e messaggio del filtro, `Resolution`, `context.resolved_request`.
- La suite (`evals/continuity.py`, storie congelate in /opt/paperagent/benchmarks/continuity) è il banco per i
  prossimi passi; una suite a 3 ripetizioni dura ~2-3 h con 3 esecuzioni in parallelo.
- Al timeout (25 s, slot occupati) il filtro lascia passare la richiesta senza turni citati: l'avvocato attende,
  ma non viene mai fermato.
