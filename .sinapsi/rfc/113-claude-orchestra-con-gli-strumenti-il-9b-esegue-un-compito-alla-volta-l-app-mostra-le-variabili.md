# RFC 113 — Claude orchestra con gli strumenti, il 9B esegue un compito alla volta, l'app mostra le variabili

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**
> Costruisce la regola 7 di AGENTS.md («Who sees what») e chiude la leva 8 di rfc/064 Consequences. Richiesta
> dell'utente del 10-12: il 9B non riceve mai la richiesta dell'avvocato; Claude la capisce, la divide in compiti
> singoli e parla da solo, come un unico assistente.

## Release criterion
- **Contratto pubblico**: protocollo 2 (`X-Protocol-Version: 2`); un'app del protocollo 1 riceve 409 «aggiornala».
  L'evento `plan` (§ Piano) è additivo: un'app che non lo conosce lo ignora.
- **Comportamento osservabile**: con il pianificatore acceso (`PLANNER_PROVIDER=claude`) nessun testo del
  messaggio o della cronologia dell'utente entra nei messaggi del 9B (test che lo dimostra sul testo inviato:
  `test_conductor.py::test_the_9b_never_reads_the_lawyers_message`); nessun testo dei tool né nome di file entra
  in quello che legge Claude (`test_claude_reads_back_only_its_own_words_and_never_the_names_of_the_files`).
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
  Parla in prima persona come unico assistente: «ho letto», «ho scritto», mai di «modello», «server» o «strumenti».
- **Il 9B** esegue **un compito alla volta** scritto da Claude, con le variabili già sostituite. Non riceve mai
  il messaggio né la cronologia dell'utente. Quello che scrive torna come variabile.
- **L'app** esegue le azioni di Claude e mostra al posto di ogni variabile il suo valore.

### 2. Il catalogo di Claude (`agent/catalog.py`, unica definizione)
- `piano(capito, tipo, passi)` per primo (§ Piano).
- Lavoro sui dati (il 9B; `catalog.Task` READ/WRITE/EDIT, cosa la corsa può cambiare in `Plan.writable`):
  - `leggi(compito, valori?)`: risponde su allegati, documento aperto e fonti. Il testo diventa `{RISPOSTA_n}`,
    ogni nome in `valori` (es. `TOTALE_FATTURE`) una variabile col dato. Il gate `READ_ONLY` rifiuta ogni scrittura.
  - `scrivi_documento(compito)` crea un documento nuovo e lo apre; `modifica_documento(compito)` cambia l'aperto.
- Azioni nell'app (nessun dato riservato): `nuovo_documento()`, `mostra(area, visibile)` (`conversazioni` o
  `pannello`), `apri_browser(indirizzo?)`, `vai_a_pagina(pagina)` con lo stesso nome sul filo (`AssistantActions`
  da `gen_dart.py`); `esporta(formato)` diventa `export_pdf`/`export_file` nei formati che l'app dichiara. L'app
  valida: `mostra` solo sulla chat sullo schermo, `apri_browser` solo http(s).
- Ogni strumento tranne `piano` prende `passo`; il conduttore lo toglie prima dell'app. Dopo un compito che cambia
  il documento, o `nuovo_documento`, il conduttore lo rilegge per il compito seguente.

### 3. Le variabili (`agent/variables.py`, forma in `protocol.VARIABLE`)
- Forma `{NOME}`, `NOME` = `[A-Z][A-Z0-9_]{1,31}`. Del server: `DOC_n`, `DOCUMENTO`, `RISPOSTA_n`, `NOTA_n`
  (lettura non riuscita), `DOMANDA_n`, `VERIFICA_n` (§ Piano). Di Claude: i nomi in `valori`, mai con quei prefissi.
- Valori per conversazione nella nota `variables` del fascicolo; numerazione che non riparte.
- Evento `variables {values}` prima del testo che le usa. L'app sostituisce al momento di mostrare (anche nella
  copia e nel piano), salva i valori con la chat e rimanda il testo **come Claude l'ha scritto**. Nella risposta
  un valore breve (≤120 caratteri, una riga: importo, data, nome) è messo in evidenza (`markedValues`, `==…==`).
- Le schede (`digest`) vanno in cronologia come turni `card: true`: il 9B in locale le legge
  (`context.joined_cards`), il conduttore le scarta (regola 4). Nei compiti il server sostituisce i valori.

### 4. L'esito che Claude riceve
- Composto dal server dai fatti della corsa, mai dal testo: «Fatto.»/«Non completato (motivo).» e cosa è cambiato
  (documento creato con n pagine, modifiche applicate alle pagine …), poi le variabili prodotte.
- Un compito che scrive o modifica non consegna parole del 9B: niente `{NOTA_n}`, solo i fatti e una domanda.
  Gli hook che giudicano solo il testo della chat (`hooks.CHAT_ONLY`) non girano.
- Per le azioni nell'app: «Fatto.» o «Non riuscito».

### 5. La conversazione nel worker
- `agent_providers.claude_code.ClaudeCodeLogin.converse(prompt, tools, call, max_turns)`: Claude Agent SDK con
  strumenti MCP nel processo figlio; ogni chiamata passa al genitore e torna col risultato.
- Sul socket, una riga per messaggio: API → `{holder, prompt, selection?}`, worker → `{"call"}` / `{"reply"}` /
  `{"error"}`, API → `{"result": {text, error}}`. Una chiamata alla volta. `TURN_BUDGET` 1200 s, 24 turni.
- Senza Claude il turno finisce con un errore di servizio: il 9B non risponde mai al posto suo.
- `deploy/personal-planner.sh` prova il worker con `conductor.probe` (un turno sintetico) prima dello switch.

### 6. Tolti
IntentGate sotto Claude, `prepare_work` e appunti, copertina, `Receipt`, scheda «Risultato privato», stati «Piano
ricevuto da…», provider codex/gemini del pianificatore, `bounded_planner` (resta sullo shelf). In locale
(`PLANNER_PROVIDER=local`, sviluppo) il 9B resta com'è.

### 7. Guardie meccaniche
- Un compito che riporta 10 parole di fila del messaggio dell'utente è rifiutato: Claude lo riscrive. Il testo
  che l'avvocato detta tra virgolette si può riportare tra virgolette.
- Il gate del linguaggio di servizio rifiuta nei documenti i marcatori interni (`(Sistema:`, `RICHIESTA:`,
  appunti di lavoro, variabili `{NOME}` del server).

## Piano, intento, cronologia, esiti (aggiunta del 10-12, richiesta dell'utente)
- **Piano** (`piano`, `Kind.PLAN`): primo strumento di ogni richiesta che legge o lavora.
  - `capito` (2-4 frasi in prima persona: scopo, documenti, persone e dati nominati, cosa consegna) è il primo
    testo del turno, detto una volta.
  - `passi` (≤8) diventano l'evento `plan {items: [{text, state}]}`, stati `protocol.PlanState`
    (generati in Dart come `PlanStates`); l'app li spunta nella riga del lavoro del turno (`progress`), che a
    turno finito si chiude in «Fatto in … · n di m passi».
  - Ogni chiamata col suo `passo` lo porta a in corso, poi fatto o non riuscito; un piano rifatto tiene i fatti.
- **Intento**: `tipo` `risposta` (sapere, capire, verificare) o `lavoro`. Guardie:
  - un compito prima del piano è rifiutato;
  - sotto `risposta` sono rifiutati scrivi, modifica, nuovo documento ed esporta.
  - Il prompt di sistema insegna i due casi, il saluto senza strumenti, la richiesta breve che continua la
    precedente e un Markdown sobrio (paragrafi brevi, elenchi, grassetto solo per ciò che non va perso).
- **Cronologia** (`conductor.seen`):
  - dal testo dell'utente si toglie la riga dei file che l'app aggiunge (`protocol.ATTACHMENTS_MARKER`,
    generato in Dart; l'app nuova non la manda più);
  - dei testi dell'assistente restano solo i paragrafi che Claude ha scritto: impronte nella nota `said` del
    fascicolo, salvate prima di mandarli;
  - ogni altro testo (vecchie risposte del 9B, note dell'app) diventa `[testo non disponibile]`.
- **Esiti**:
  - una domanda finale del 9B diventa `{DOMANDA_n}`; un'offerta («Vuoi che…?») si scarta;
  - i resoconti del server (critica, precedenti) diventano `{VERIFICA_n}` con i soli conteggi dei punti aperti.

## Alternatives
- **Un passo per chiamata, ciclo nell'API** (worker a domanda e risposta): niente strumenti nativi, trascrizione
  ricostruita a testo a ogni passo; scartata.
- **Chiave API Anthropic** invece del login: regola 1 e abbonamento del titolare (rfc/064 §4.2).
- **Ramo di compatibilità per le app del protocollo 1**: valori resi dal server e cronologia da ricostruire;
  l'updater funziona (b4402), quindi si alza il protocollo.
- **Testo intermedio di Claude inoltrato dal worker** invece di `piano`: richiede di cambiare `agent_providers`
  e non dà la lista da spuntare; scartato.

## Decision
Accettata dall'utente il 10-12 («risolvi tutte queste cose di comunicazione»); § Piano richiesta il 10-12 sera.
Deploy e release solo con OK.

## Consequences
- Il 9B vede compiti più corti e puliti; Claude paga più turni per richieste composte (+1 per il piano).
- La ripetizione a coppia (`Pair.reruns`, `checks.restoring`) non scatta più sotto Claude: da riattivare per i
  compiti o da togliere.
- Le conversazioni nate prima della nota `said` mostrano a Claude le risposte precedenti come testo non
  disponibile: si perde quel contesto, non si espone nulla.
- Aperti: cifratura a riposo dei valori nell'app (regola 7 dice «encrypted»); streaming della risposta finale
  di Claude; prova delle azioni nell'app reale.
- **Ultimo passo, molto più avanti**: rifare il fine-tuning del 9B con tutti gli strumenti in italiano (nomi e
  parametri coerenti, es. `page`/pagine, stili con proprietà, rifiuti brevi), sui compiti come Claude li scrive.
