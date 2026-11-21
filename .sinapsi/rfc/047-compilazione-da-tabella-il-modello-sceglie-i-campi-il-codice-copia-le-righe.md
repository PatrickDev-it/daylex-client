# RFC 047 — Compilazione da tabella: il modello sceglie i campi, il codice copia le righe

> Status: **RELEASED** 18-11-2026 09:06 UTC, pacchetto 5b992f8b693b (perf-r 7f39337, `TABLE_FILL=on` in 7587fc4;
> master 768e429). Seguito **RELEASED** 19-11-2026 07:48:56 UTC, ed3ca33f5bbd (fill-count-b-20261119 816aa39, master
> 8e1790a): il riepilogo nomina le righe lasciate fuori da «righe» (§19-11). · Classification: **RELEASED** dopo misure.

## Release criterion
Cambia il comportamento osservabile e il contratto pubblico: c'è un nuovo strumento che il modello legge. Il contratto
dell'app resta com'è.

## Context
- 13-11: un avvocato chiede di ripetere una pagina modello per ogni riga di una tabella allegata (37 righe); qui solo
  la forma della richiesta e i numeri. Il modello prova a scrivere 37 pagine in una chiamata, si ferma a 4096 token
  dopo 146 s (bozza scartata), crea solo la pagina 1; il run chiude per inattività (202 s, `done_idle`).
- Anche con più spazio: circa 10.000 token (6-7 minuti, limite di 12 passi) e nomi, codici fiscali e date ricopiati a
  mano senza controllo. Gli studi lo fanno spesso: ricorsi collettivi, diffide in serie, lettere a molti destinatari.

## Decision (come è costruito)
1. **Tabelle lette dall'originale, quando servono.**
   - `ooxml.tables` restituisce le tabelle del corpo di un .docx come righe di celle. Usa lo stesso parsing di
     `ooxml.read`, e il testo di `read` è rimasto identico byte per byte.
   - `Store.tables` rilegge i byte dalla tabella `uploads` (per sha). Niente migrazione e niente colonna nuova: vale
     anche per i fascicoli già caricati.
   - PDF e immagini non hanno tabelle leggibili. Lo strumento lo dice e il modello lo spiega con parole sue (rfc/039).
2. **Strumento server `compila_da_tabella`, in serie.**
   - Si dichiara con `runs_on="server"`, `series=True`, `switch="table_fill"` e `reads_attachments`, ed è l'ultimo
     della lista: il prefisso stabile (rfc/003) cambia solo in coda.
   - Argomenti, in italiano come la lingua del modello:
     - `allegato`, `pagina`;
     - `campi` = [{`testo`, `colonna`}], dove `testo` è il testo esatto della pagina e `colonna` è un numero o
       un'intestazione;
     - `tabella` (default 1), `intestazione` (righe di intestazione, default 1), `righe` ("a-b");
     - `mantieni_modello`; `lascia_vuoti` (solo per spazi che devono restare vuoti, per esempio una firma a mano).
   - Il registro distingue `SERVER_TOOLS` da `SERIES_TOOLS`, e `offers(tool, settings)` decide l'offerta.
     - Spento: lo strumento non è in `LLM_TOOLS` né nel catalogo del filtro d'ingresso. Elenchi e catalogo sono
       identici byte per byte a prima. Una chiamata viene rifiutata come strumento sconosciuto.
     - La corsia di sola lettura non lo riceve mai.
3. **Cosa fa il codice (`series.expand`).**
   - Controlla i campi e rifiuta con il motivo, così il modello corregge e rimanda:
     - ogni testo deve comparire nella pagina modello; ogni colonna deve esistere (se no elenca le colonne);
     - il tetto è di 200 righe per chiamata: oltre, si procede a tranche.
   - Uno **spazio** è `____`, `....`, `……`, oppure un segnaposto tra parentesi quadre («[codice fiscale]»). Un campo ne
     copre uno solo: il codice sostituisce solo lo spazio e le parole attorno restano («codice fiscale ____»).
   - Rifiuti aggiunti dopo le misure, ciascuno per un errore silenzioso visto (tabella sotto):
     - un testo senza lettere né cifre ripetuto nella pagina («____» tre volte);
     - un testo con più spazi, cioè più dati diversi in un campo solo;
     - un segnaposto che nomina una colonna mandato a un'altra colonna;
     - uno spazio, o un segnaposto che nomina una colonna, che resterebbe senza campo nelle pagine compilate (salvo
       `lascia_vuoti`), con le parole vicine nel messaggio.
   - Copia le celle senza spazi ai bordi, in un solo passaggio (prima il testo più lungo). Salta le righe vuote e
     quelle con un numero di celle diverso dall'intestazione (celle unite). Conta le celle vuote per campo.
   - La serie prende il posto della pagina modello: `update_page` per la riga 1, poi un `add_page` per ciascuna delle
     altre. Con `mantieni_modello` usa solo `add_page`, dopo il modello. L'app riceve chiamate che già esegue.
4. **Stessi controlli, un passo solo.**
   - La chiamata deve essere da sola nel suo messaggio.
   - Ogni pagina passa da `first_refusal`, con gli stessi controlli di una pagina scritta dal modello (lingua, fatti,
     riservati, ambito della modifica).
   - Se una pagina viene rifiutata si rifiuta tutta la serie, prima che arrivi all'app. Se l'app rifiuta una pagina,
     la serie si ferma lì.
5. **Il modello riceve solo numeri.** Per esempio: «37 pagine compilate su 37 righe (righe dati 1-37)», più righe
   saltate e celle vuote; dal 19-11 anche le righe lasciate fuori da «righe», con il numero vero della tabella. Le
   celle non tornano mai al modello; il run log tiene `tableFill` {rows, pages, skipped, empty}, mai una cella.
6. **Provenienza.** Nessuna citazione visibile per ogni valore: i valori stanno nel fascicolo, e i controlli sui fatti
   li trovano lì come per qualunque testo tratto dagli allegati.

## Alternatives (respinte)
- Più spazio di scrittura, una pagina alla volta: restano i 6-7 minuti, il limite di passi e nessuna garanzia.
- Valori passati dal modello: li ricopierebbe comunque. Stampa in serie nell'app: nuovo contratto e rilascio
  dell'app. Risposta prefatta: vietata (rfc/039). Tabelle salvate all'ingresso: l'originale è già in `uploads`.

## Verifica senza GPU
- `tests/test_table_fill.py`: 37 righe → 37 pagine con celle esatte (anche con `edit_scope`); spento → strumento
  sconosciuto; una pagina rifiutata ferma la serie prima dell'app; righe unite o vuote, celle vuote; un solo
  passaggio; tabelle uguali a quelle di `read`; per ogni variante della misura, le pagine attese. Ogni rifiuto del
  punto 3 ha un test che fallisce senza la sua modifica.
- Suite sul commit rilasciato 7f39337: 998 passati, solo i 7 fallimenti noti (Dart assente, ops). ruff e mypy puliti.

## Misura e rilascio (18-11, istanza eval 8797, nessun avvocato al lavoro)
- `evals/table_fill_e2e.py`, tabella fittizia di 37 righe, 6 varianti × 3: `base`, `intestazione_2`, `cella_vuota`,
  `conteggio_36` (la richiesta dice 36), `spazi_vuoti`, `precompilato`. Per run: `done`, pagine = righe, ogni pagina
  uguale al modello con la sua riga, celle esatte, < 60 s, `tableFill` nel run log; in `conteggio_36` la risposta
  dice 37.
- Regola di rilascio fissata prima: nessun run con dati sbagliati o mancanti senza che la risposta lo dica; varianti
  con campi nominati ≥ 2/3; ogni run < 60 s.
- conv e cont con l'interruttore acceso (0b23574a5ef0, prima misura): nessuna regressione, letture degli allegati
  invariate, lo strumento in 0 run dove nessuno chiedeva una tabella. Il descrittore è cambiato dopo di poco.

| Misura | Pacchetto | Passati | Errore silenzioso visto → chiuso in | max s |
|---|---|---|---|---|
| t18 | 0b23574a5ef0 | 13/18 | «____» uguali: il nome in tutti e tre i campi → f0a8531 | 45 |
| t18b | 1b4df9e5eb4b | 13/18 | frase di spazi in un campo; titolo con «____» rimasto → 041bcfe | 38 |
| t18d | 4f0461a730a6 | 14/18 | colonne scambiate; parole attorno al segnaposto perse → 4b41ddd | 84 |
| t18e | 775f83c1f008 | 14/18 | frase di segnaposto [..]; titolo «[nome]» rimasto → 7f39337 | 90 |
| **t18f** | **5b992f8b693b** | 12/18 | una riga persa (visto il 19-11, sotto) → 816aa39 | **40** |
| t18g | 6296c8bc4830 | 12/18 | nessuno; 2 `step_limit`, un ripiego a mano di 144 s | 84 |

- **t18f rilasciato**: tutti i run sotto 60 s. Varianti: `spazi_vuoti` e `precompilato` 3/3; `base`, `cella_vuota`,
  `intestazione_2` 2/3; `conteggio_36` 0/3. Allora contato come «nessun errore silenzioso»: sbagliato (§19-11).
  Gli altri fallimenti sono deviazioni dette nella risposta: modello tenuto senza richiesta; una pagina
  d'intestazione (intestazione 0) con la risposta che dice 38.
- t18g (7bd5b8d: riga dati uguale al segnaposto = intestazione, rifiutata) chiude quell'ultimo caso, ma ha misurato
  peggio (step_limit, 84 s): resta come tag `archive/table-fill-20261118`, non rilasciato.
- Rilascio con `t1811_release.sh`: backup `api.env.pre-t1811-20261118T090620Z`, `rollout-api.sh`, controlli (health,
  /admin 200, termini, run di prova 34 s, goals). Il messaggio di manutenzione ha un tetto di 500 caratteri.

## 19-11: una persona persa in `conteggio_36` (correzione e seguito)
- **Correzione.** In t18f `conteggio_36#2` il modello ha mandato `righe "1-36"` (il «36» dell'avvocato): 36 righe
  copiate su 37, modello tenuto, risposta «tutte le 36 persone». Il riepilogo diceva solo «righe dati 1-36 di 37».
- Misura del 19-11, istanza 8797, interruttori di produzione (t18T), a coppie alternate; regola scritta prima di ogni
  serie (`benchmarks/continuity/rule_s1911e.txt`, `rule_s1911g.txt`):

| pacchetto | run | PASS | righe perse (in silenzio) | modello tenuto | altro |
|---|---|---|---|---|---|
| produzione bc24101a0409 | 20 | 12 | 3 (3) | 1 | il «36» nella risposta |
| A 618753b9f8dc (85ce76a) | 20 | 13 | 0 | 2 | rifiuti di argomenti in 4 dei 10 run di s1911e, 1 `step_limit` |
| **B ed3ca33f5bbd (816aa39)** | 14 | 8 | 2 (0) | 1 | 0 rifiuti, 0 `step_limit` |

- **A** = il riepilogo nomina le righe fuori da «righe» con il numero vero, più la riga `righe` della descrizione
  riscritta («un numero detto nella richiesta non è un intervallo»). Suite su A: conv 7/8 · 2/3 · 5/6, single 7/7 ·
  5/5, continuità 10/10 · 10/10 · 5/5. La regola vietava ogni run con meno di 37 pagine: il suo `step_limit` (11
  rifiuti, solo la pagina modello) la viola → **non rilasciato** (tag `archive/fill-count-20261119`). I rifiuti
  vengono dalla descrizione nuova: produzione 0 su 10 nello stesso intervallo; due run hanno modificato il modello
  prima della serie (37 pagine, celle esatte, nessuna uguale al modello).
- **B** = solo il riepilogo. Prompt ed elenco strumenti identici byte per byte alla produzione (cattura 270aa440c6f8,
  169 test, 1378 chiamate); 1047 test passati, ruff pulito. Regola: almeno una riga persa e ognuna detta nella
  risposta; ≤ 1 run con rifiuti; nessuno `step_limit`; PASS + perdite dette ≥ 8/14. Esito: 2 run da 36 righe, le due
  risposte danno 37; 0 rifiuti; 8 + 2 = 10 → **rilasciato** 07:48:56 UTC con `s1911r/install-b.sh` (health, /admin
  200, termini, run di prova 25.6 s, goals); pacchetto installato = 816aa39, 97 file uguali. Rollback:
  `/opt/paperagent/api-backups/paperagent_server.20261119T074827Z` (bc24101a0409), poi riavvio della sola API.

## Consequences
- **Prompt:** con l'interruttore acceso l'elenco degli strumenti cresce in coda, e la cache dei prefissi riparte per un
  turno. Una riga della descrizione è prompt: si misura come un prompt (A).
- **Contratto app:** lo strumento non è in `APP_TOOLS` né nei `.g.dart`. Lo verificano `test_tool_contract` e
  `test_protocol`.
- **Aperto:**
  - B rende detta la riga persa, non la evita: il modello ripete il «36» in circa 1 run su 7. Una cura dal lato del
    codice, senza toccare la descrizione, va misurata con ≥ 20 run per pacchetto;
  - il modello tiene la pagina modello senza richiesta (1-2 run su 20, documenti completi);
  - 7bd5b8d da rimisurare insieme a una cura per lo `step_limit`;
  - le tabelle dei PDF, in una RFC separata se servono;
  - il formato della tabella del 13-11 non l'ho letto (fascicoli dei beta tester): se è un PDF, la v1 non lo copre.
