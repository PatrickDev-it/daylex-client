# RFC 047 — Compilazione da tabella: il modello sceglie i campi, il codice copia le righe

> Status: **RELEASED** 18-11-2026 09:06 UTC, pacchetto 5b992f8b693b (perf-r 7f39337, `TABLE_FILL=on` in 7587fc4;
> master 768e429). · Classification: **RELEASED** dopo sei misure del mattino del 18-11 (sotto).

## Release criterion
Cambia il comportamento osservabile e il contratto pubblico: c'è un nuovo strumento che il modello legge. Il contratto
dell'app resta com'è.

## Context
- 13-11: un avvocato chiede di usare una pagina del documento come modello e di ripeterla per ogni riga di una tabella
  allegata (37 righe). Qui riporto solo la forma della richiesta e i numeri, nessun dato del caso.
- Cosa è successo (run log, 202 s, `done_idle`):
  - il modello prova a scrivere le 37 pagine in una sola chiamata;
  - si ferma a 4096 token dopo 146 s, e la bozza troncata viene scartata;
  - crea solo la pagina 1;
  - due modifiche successive non cambiano nulla, vengono rifiutate e il run si chiude per inattività.
- Anche con più spazio resterebbero due problemi:
  - **tempo**: circa 10.000 token da scrivere, cioè 6-7 minuti, con il limite di 12 passi;
  - **precisione**: nomi, codici fiscali e date ricopiati a mano, senza nessun controllo sulle cifre.
- Gli studi lo fanno spesso: ricorsi collettivi, diffide in serie, lettere a molti destinatari.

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
   saltate e celle vuote. Le celle non tornano mai al modello; il run log tiene `tableFill` {rows, pages, skipped,
   empty}, mai il contenuto di una cella.
6. **Provenienza.** Nessuna citazione visibile per ogni valore: i valori stanno nel fascicolo, e i controlli sui fatti
   li trovano lì come per qualunque testo tratto dagli allegati.

## Alternatives (respinte)
- **Più spazio di scrittura, una pagina alla volta:** restano i 6-7 minuti, il limite di passi e nessuna garanzia sulle
  cifre.
- **I valori passati dal modello allo strumento:** li ricopierebbe comunque il modello, con lo stesso rischio.
- **Una stampa in serie nell'app (Dart):** cambierebbe il contratto e richiederebbe un rilascio dell'app.
- **Una risposta prefatta:** vietata da rfc/039.
- **Tabelle salvate all'ingresso, con migrazione dello schema:** l'originale è già in `uploads`.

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
| **t18f** | **5b992f8b693b** | 12/18 | nessuno | **40** |
| t18g | 6296c8bc4830 | 12/18 | nessuno; 2 `step_limit`, un ripiego a mano di 144 s | 84 |

- **t18f rilasciato**: unico pacchetto senza errori silenziosi e con tutti i run sotto 60 s. Varianti: `spazi_vuoti`
  e `precompilato` 3/3; `base`, `cella_vuota`, `intestazione_2` 2/3; `conteggio_36` 0/3 solo per il numero nella
  risposta (documenti giusti, 37 pagine). I fallimenti sono deviazioni del modello dette nella risposta: modello
  tenuto senza richiesta; una pagina d'intestazione (intestazione 0) con la risposta che dice 38.
- t18g (7bd5b8d: riga dati uguale al segnaposto = intestazione, rifiutata) chiude quell'ultimo caso, ma ha misurato
  peggio (step_limit, 84 s): resta sul branch `table-fill-20261118`, non rilasciato.
- Rilascio con `t1811_release.sh`: backup `api.env.pre-t1811-20261118T090620Z`, `rollout-api.sh`, controlli (health,
  /admin 200, termini, run di prova 34 s, goals). Rollback: `/opt/paperagent/api-backups/paperagent_server.
  20261118T090621Z` più il backup di api.env, poi riavvio della sola API.
- Il messaggio di manutenzione ha un tetto di 500 caratteri (`operations_api`): quello con la nuova frase andava oltre
  (422) ed è stato riscritto più corto (467).

## Consequences
- **Prompt:** con l'interruttore acceso l'elenco degli strumenti cresce in coda, e la cache dei prefissi riparte per un
  turno.
- **Contratto app:** lo strumento non è in `APP_TOOLS` né nei `.g.dart`. Lo verificano `test_tool_contract` e
  `test_protocol`.
- **Aperto:**
  - deviazioni del modello, non del codice: tiene il modello senza richiesta; ripete il «36» dell'avvocato; raro
    `step_limit` con risposta onesta; una modifica del modello prima della serie ha tolto un paragrafo (1 run);
  - 7bd5b8d da rimisurare insieme a una cura per lo `step_limit`;
  - le tabelle dei PDF, in una RFC separata se servono;
  - il formato della tabella del 13-11 non l'ho letto (fascicoli dei beta tester): se è un PDF, la v1 non lo copre.
