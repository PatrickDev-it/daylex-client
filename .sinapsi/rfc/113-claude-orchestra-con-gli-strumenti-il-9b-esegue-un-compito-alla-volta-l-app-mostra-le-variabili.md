# RFC 113 — Claude orchestra con gli strumenti, il 9B esegue un compito alla volta, l'app mostra le variabili

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**
> Costruisce la regola 7 di AGENTS.md («Who sees what») e chiude la leva 8 di rfc/064 Consequences. Richiesta
> dell'utente del 10-12: il 9B non riceve mai la richiesta dell'avvocato; Claude la capisce, la divide in compiti
> singoli e parla da solo, come un unico assistente.

## Release criterion
- **Contratto pubblico**: protocollo 2 (`X-Protocol-Version: 2`); un'app del protocollo 1 riceve 409 «aggiornala».
- **Comportamento osservabile**: con il pianificatore acceso (`PLANNER_PROVIDER=claude`) nessun testo del
  messaggio o della cronologia dell'utente entra nei messaggi del 9B (test che lo dimostra sul testo inviato:
  `test_conductor.py::test_the_9b_never_reads_the_lawyers_message`).
- **Runtime**: unità `daylex-planner@` con `RuntimeMaxSec` = `TURN_BUDGET` + grazia; `agent_providers` 0.5.0.

## Context
Audit del 09-12 (sola lettura), verificato riga per riga:
- l'IntentGate del 9B classifica la richiesta; Claude vede solo codici (Goal/Action) e sceglie ≤4 azioni;
- il 9B riceve la richiesta **così com'è scritta** più «appunti di lavoro» scritti da lui, che a volte finiscono
  nei documenti come ragionamento;
- in ibrido il testo del 9B si butta e Claude sceglie frasi da un elenco (`Receipt`): gli esiti del server
  (critica, sentenze) non arrivano, e due voci («Piano ricevuto da Claude», «scheda riservata») rivelano due agenti;
- Claude non vede strumenti: non può aprire un documento vuoto, il browser o un pannello.

## Proposal
### 1. Ruoli
- **Claude** (Opus, worker `daylex-planner@`) è l'unico interlocutore. Riceve il messaggio e la cronologia
  come scritti (regola 2), i materiali solo come variabili con tipo e pagine, e il catalogo degli strumenti.
  Parla in prima persona, all'avvocato, come unico assistente: mai di «modello», «server» o «strumenti».
- **Il 9B** esegue **un compito alla volta** scritto da Claude: un'istruzione operativa con le variabili già
  sostituite. Non riceve mai il messaggio né la cronologia dell'utente. Quello che scrive torna come variabile.
- **L'app** esegue le azioni di Claude e mostra al posto di ogni variabile il suo valore.

### 2. Il catalogo di Claude (`agent/catalog.py`, unica definizione)
Lavoro sui dati (il 9B, sul server; `catalog.Task` READ/WRITE/EDIT decide cosa la corsa può cambiare):
- `leggi(compito, valori?)`: risponde su allegati, documento aperto e fonti di legge. Il testo diventa
  `{RISPOSTA_n}`; ogni nome in `valori` (es. `TOTALE_FATTURE`) diventa una variabile con il dato puntuale.
  Sola lettura: il gate `READ_ONLY` rifiuta ogni scrittura, quali che siano le parole del compito.
- `scrivi_documento(compito)`: crea un documento nuovo e lo apre; le parole del 9B diventano `{NOTA_n}`.
- `modifica_documento(compito)`: modifica il documento aperto; idem `{NOTA_n}`.

Azioni nell'app (nessun dato riservato): `nuovo_documento()`, `mostra(area, visibile)` con area
`conversazioni` o `pannello`, `apri_browser(indirizzo?)`, `vai_a_pagina(pagina)`, `esporta(formato)`.
Le prime quattro hanno lo stesso nome sul filo (`tool_call`), generate in Dart da `gen_dart.py`
(`AssistantActions`, aree comprese); `esporta` diventa `export_pdf`/`export_file`, solo nei formati che l'app
dichiara. L'app le valida: `mostra` solo se la chat è quella sullo schermo, `apri_browser` solo http(s).
Dopo un compito che cambia il documento, o dopo `nuovo_documento`, il conduttore lo rilegge (`read_document`)
per il compito seguente.

### 3. Le variabili (`agent/variables.py`, forma in `protocol.VARIABLE`)
- Forma `{NOME}`, `NOME` = `[A-Z][A-Z0-9_]{1,31}`. Del server: `DOC_n` (allegato n), `DOCUMENTO` (aperto),
  `RISPOSTA_n`, `NOTA_n`. Di Claude: i nomi che chiede in `valori`, mai con quei prefissi.
- Valori per conversazione sul server, nella nota `variables` del fascicolo; numerazione che non riparte.
- Evento `variables {values}` prima del testo che le usa; l'app sostituisce al momento di mostrare (anche nella
  copia), salva i valori con la chat e rimanda in cronologia il testo **come Claude l'ha scritto**.
- Le schede (`digest`) vanno in cronologia come turni `card: true`: il 9B in locale le legge unite alla risposta
  (`context.joined_cards`), il conduttore le scarta e Claude non le vede mai (regola 4).
- Nei compiti per il 9B il server sostituisce le variabili con i valori (`{DOC_1}` → «doc. 1 «nome»»).

### 4. L'esito che Claude riceve
Composto dal server dai fatti della corsa, mai dal testo: «Fatto.»/«Non completato (motivo).», cosa è cambiato
(documento creato con n pagine, modifiche applicate alle pagine …) e le variabili prodotte (`{RISPOSTA_2}`,
`TOTALE_FATTURE` trovato/non trovato). Per le azioni nell'app: «Fatto.» o «Non riuscito».

### 5. La conversazione nel worker
- `agent_providers.claude_code.ClaudeCodeLogin.converse(prompt, tools, call, max_turns)`: Claude Agent SDK con
  strumenti MCP nel processo figlio; ogni chiamata passa al genitore e torna col risultato.
- Sul socket, una riga per messaggio: API → `{holder, prompt, selection?}`, worker → `{"call"}` / `{"reply"}` /
  `{"error"}`, API → `{"result": {text, error}}`. Una chiamata alla volta. `TURN_BUDGET` 1200 s, 16 turni.
- Senza Claude il turno finisce con un errore di servizio: il 9B non risponde mai al posto suo.
- `deploy/personal-planner.sh` prova il worker con `conductor.probe` (un turno sintetico) prima dello switch.

### 6. Tolti
IntentGate sotto Claude, `prepare_work` e appunti di lavoro, copertina, `Receipt` e report, scheda «Risultato
privato» (server e app), stati «Piano ricevuto da…» / «Piano cloud non disponibile…», provider codex/gemini del
pianificatore, `bounded_planner` dalla composizione (resta sullo shelf). In locale (`PLANNER_PROVIDER=local`,
sviluppo) il 9B resta com'è.

### 7. Guardie meccaniche
- Un compito che riporta 10 parole di fila del messaggio dell'utente è rifiutato: Claude lo riscrive. Il testo
  che l'avvocato detta tra virgolette si può riportare tra virgolette.
- Il gate del linguaggio di servizio rifiuta nei documenti i marcatori interni (`(Sistema:`, `RICHIESTA:`,
  appunti di lavoro, variabili `{NOME}` del server).

## Alternatives
- **Un passo per chiamata, ciclo nell'API** (worker a domanda e risposta): niente strumenti nativi, trascrizione
  ricostruita a testo a ogni passo; scartata.
- **Chiave API Anthropic** invece del login: regola 1 e abbonamento del titolare (rfc/064 §4.2).
- **Ramo di compatibilità per le app del protocollo 1**: valori resi dal server e cronologia da ricostruire;
  l'updater funziona (b4402), quindi si alza il protocollo.

## Decision
Accettata dall'utente il 10-12 («risolvi tutte queste cose di comunicazione»). Deploy e release solo con OK.

## Consequences
- Il 9B vede compiti più corti e puliti; Claude paga più turni per richieste composte.
- La ripetizione a coppia (`Pair.reruns`, `checks.restoring`) non scatta più sotto Claude: da riattivare per i
  compiti o da togliere.
- Aperti: cifratura a riposo dei valori nell'app (regola 7 dice «encrypted»); streaming della risposta finale
  di Claude; prova delle azioni nell'app reale.
