# RFC 050 — Claude orchestra e scrive, il modello locale da 9B legge i documenti: un solo confine per i dati e 20 avvocati sullo stesso hardware

> Status: **PROPOSED** · Classification: **FUTURE RELEASE**

## Release criterion
Public contract invariato: il protocollo dell'app (NDJSON, tool_call verso l'app, versione) non cambia, nessuna app
installata va aggiornata. Observable behaviour: nel registro di ciò che esce verso Anthropic non compare mai un
identificativo né il testo di un allegato; qualità non inferiore alla produzione sulle stesse suite; 20 avvocati
simulati serviti in parallelo sullo stesso server.

## Context
- Feedback degli studi: il modello non è abbastanza intelligente, è lento e regge 4 avvocati. L'infrastruttura intorno
  (fonti in vigore, fascicolo, controlli sulle modifiche e sulla risposta, streaming verificato) si è dimostrata utile.
- Oggi: Qwen3.8-27B UD-IQ3_XXS, 4 slot × 32.768 token su una GPU da 16 GB. Una richiesta tiene uno slot per tutto il
  ciclo (fino a 12 passi × 4096 token). Primo testo sulle corse reali del CEO: 17–41 s (rfc/040). La scansione del
  18-11 non ha trovato nulla entro 16 GB che batta il 27B: il limite è il modello, non l'harness.
- Ogni chiamata al modello passa da un punto: `Scheduler.generate` e `Scheduler.structured` (agent/scheduler.py) sopra
  `LlmClient` (kit/llm.py). Chiamanti: runs, pipeline, hooks, scope, semantic_audit.
- Il dossier Architettura (e verosimilmente gli accordi con gli studi) promette: «Nessun dato del cliente va a servizi
  di intelligenza artificiale esterni». Questo RFC cambia quella promessa: prima vanno rivisti i contratti.
- Richiesta dell'utente (20-11): Claude come cervello (capisce, orchestra gli strumenti, contesto ampio, controlla il
  lavoro); documenti e dati sensibili solo sul modello locale da 9B; almeno 20 avvocati sullo stesso hardware.

## Proposal

### 1. Tre ruoli, un confine
- **Claude, il cervello**: interpreta la richiesta, pianifica, chiama gli strumenti, ragiona sul diritto, scrive
  risposte e atti, controlla il lavoro. Non tocca mai il fascicolo né il disco.
- **Il 9B locale, il lettore**: l'unico che legge allegati e fascicolo. Pseudonimizza, estrae fatti con la pagina,
  risponde alle domande di verifica.
- **Il codice, il garante**: un solo modulo `boundary/outbound.py`, attraverso cui passa ogni byte verso Anthropic.
  Nessun altro modulo importa il client Anthropic: lo verifica check.py, come il tripwire di rfc/048.

| Dato | Verso Claude |
|---|---|
| Fonti pubbliche (Normattiva, Consulta, web filtrato) | in chiaro |
| Richiesta e cronologia della chat | pseudonimizzate |
| Bozza dell'avvocato (prodotto di Daylex) | livello 1: pseudonimizzata · livello 0: solo struttura |
| Allegati e fascicolo | mai il documento · livello 1: estratti brevi pseudonimizzati con pagina · livello 0: metadati ed esiti |
| Nomi, CF, P.IVA, IBAN, indirizzi, email, telefoni, targhe, n. RG, date di nascita | mai: segnaposto ⟦P1⟧, ⟦CF1⟧ |

Livello 0 o 1: la lettura letterale della richiesta è il livello 0. Con il livello 0 Claude non vede i fatti, quindi
controlla piano, diritto e coerenza, ma non il contenuto: i passaggi con i fatti li scrive il 9B. Il livello 1 dà il
salto di qualità, ma fa uscire fatti del caso pseudonimizzati, che per il GDPR restano dati personali (considerando
26) e toccano il segreto professionale. Il codice supporta entrambi con `BOUNDARY_LEVEL` per studio. La fase 2 li
misura entrambi; decide l'utente, con i numeri e con un parere legale.

### 2. Pseudonimizzazione: regole prima, modello in mezzo, regole dopo
A ogni messaggio in uscita, in quest'ordine:
1. Registro delle parti, estratto in locale al caricamento del fascicolo (nomi, ruoli, CF, indirizzi): sostituzione
   esatta, con varianti di maiuscole, accenti e ordine nome/cognome.
2. Rilevatori a regole. Oggi sono due: `_SENSITIVE` in agent/web_search.py e i controlli di riservatezza in
   agent/checks.py. Vanno estratti in un unico `kit/personal_data.py`, usato da web, confine e cancelli.
3. Passata del 9B (NER con schema JSON) per nomi e luoghi scritti liberamente.
4. Ricontrollo a regole, con l'elenco dei nomi ISTAT, sul testo già mascherato. Ogni candidato rimasto si maschera:
   nel dubbio non esce niente.

Gestione dei segnaposto e del registro:
- La mappa segnaposto ↔ valore vive in memoria per la corsa: mai su disco, mai nei log. L'app reinvia la cronologia a
  ogni richiesta, quindi la mappa si ricostruisce ogni volta; segnaposto stabili per conversazione.
- La reidentificazione la fa il codice, non un modello. Lo stream di Claude è trattenuto fino alla fine di ogni
  segnaposto e sostituito prima di hooks.py, che continua a controllare il testo reale.
- Per ogni chiamata, runs.jsonl registra impronte e conteggi, mai testo. In qualifica, il testo integrale delle prove
  sintetiche va in un file di audit per il banco delle fughe.

### 3. Gli strumenti di Claude, eseguiti nel nostro processo
Non esponiamo un server MCP: il connettore MCP di Anthropic richiede un server raggiungibile da Internet. Gli strumenti
restano in paperagent_server e Claude li riceve come tool del Messages API.
- `cerca_fonti`, `leggi_norma`: invariati, risultati in chiaro.
- `interroga_fascicolo(domanda, documenti?)`: il 9B legge e risponde con fatti e citazioni (documento, pagina).
  - Il codice verifica che ogni citazione compaia alla lettera nel fascicolo, così scarta le invenzioni del 9B; poi
    pseudonimizza.
  - Al livello 0 restituisce solo esiti e riferimenti.
- `verifica_affermazione(frase, riferimento)`: risponde «sì», «no» o «non trovato», con la citazione. È così che
  Claude controlla il lavoro senza vedere il documento.
- `scrivi_passaggio_dai_fatti(istruzioni)` (solo livello 0): il 9B scrive in locale il passaggio con i fatti. Claude ne
  riceve solo l'esito dei controlli.
- `cerca_web`: invariato, con il filtro dei dati personali che c'è già.
- Modifiche al documento (create_document, add_page, …): invariate. Passano da gates.py e arrivano all'app come oggi.
- I limiti del ciclo (passi, ripetizioni, budget) restano nel nostro codice.

### 4. Messages API dentro il nostro ciclo, non la CLI
- Nuovo `kit/claude.py` con la stessa interfaccia di `LlmClient.stream`. `Scheduler` sceglie il modello per ruolo:
  - `generate` (il cervello) va a Claude;
  - `structured` di lettura e pseudonimizzazione va al 9B.
  Gates, hooks, streaming per frase, cancellazione e metriche non cambiano.
- SDK Python `anthropic` asincrono, con:
  - streaming e thinking adattivo;
  - `effort` per tipo di lavoro: basso per la chat, alto per atti e pareri;
  - prompt caching sul prefisso stabile (rfc/003 lo ha già reso stabile);
  - compaction per le conversazioni lunghe;
  - fallback lato server in caso di rifiuto.
- Né la CLI di Claude Code né l'Agent SDK in produzione:
  - portano strumenti propri (Bash, Read, Write, WebFetch) che agiscono sul disco del server, dove stanno i fascicoli;
  - il confine dipenderebbe dalla configurazione di un harness di terzi invece che dal nostro codice;
  - servirebbe un sottoprocesso per richiesta;
  - un abbonamento Claude Pro/Max non è il canale per servire clienti terzi: serve una chiave API con termini
    commerciali.
  La CLI resta uno strumento di sviluppo.
- Modello, da misurare in fase 2: `claude-opus-5-5` ($4/$20 per milione di token, lettura dalla cache $0,20) contro
  `claude-sonnet-5-5` ($2/$10, più veloce). Entrambi hanno un contesto di 1M token.

## Il lettore locale, la capacità e la continuità

### 5. Il 9B
- Compiti stretti, con uscite brevi: pseudonimizzare, estrarre con citazione, verificare e, al livello 0, scrivere i
  passaggi con i fatti. Lo slot si libera in secondi, non a fine ciclo.
- Bake-off in fase 3 sui compiti, con modelli da 9B forti in italiano (tra cui Qwen3.5-9B, già usato in locale) e
  quantizzazioni da Q4 a Q8. Metriche:
  - richiamo dei nomi: obiettivo 100% sul banco;
  - fedeltà delle citazioni;
  - token al secondo con N slot.
- «Massimizzarlo» vuol dire LoRA sui compiti stretti, con dati sintetici (rfc/005, rfc/033). Mai testo dei clienti
  senza consenso (rfc/049 B4).
- Il 27B resta su disco come ritorno per almeno 4 settimane.

### 6. Capacità per 20 avvocati: stima, da verificare
- Oggi un avvocato occupa la GPU per tutta la corsa. Con Claude la GPU lavora solo per le letture: stimo da 5 a 10
  volte meno tempo GPU per richiesta.
- In più il 9B decodifica circa 2,5 volte più in fretta del 27B. In Q5–Q6 pesa circa 7 GB e ne lascia circa 7 per
  8–12 slot.
- Sono stime. Il criterio è la prova con 20 avvocati simulati.

### 7. Quando Claude non risponde
- Retry nell'SDK e fallback lato server tra modelli Claude.
- Se l'API resta irraggiungibile, modalità ridotta: il 9B risponde da solo, con un avviso scritto da un modello
  (rfc/039: nessuna frase fissa), come oggi fa la voce.
- Interruttore `BRAIN=local|claude`, per avvocato e globale: torna indietro subito, senza rilascio.

## Prerequisiti

### 8. Prerequisiti non tecnici, prima di qualsiasi dato reale
- Account API commerciale Anthropic e DPA. Richiesta di zero data retention: Opus e Sonnet 5.5 la ammettono,
  Fable 5.1 no.
- Residenza dei dati:
  - l'API Anthropic offre `inference_geo` solo `us` o `global`;
  - per elaborare in UE la via è Claude su Google Vertex AI in regione europea, che supporta streaming, tool, cache e
    thinking, ma non il fallback lato server né la modalità veloce;
  - la disponibilità di Opus e Sonnet 5.5 in regione UE è da verificare.
- Informativa e accordi con gli studi, che oggi promettono «nessun dato a IA esterne». Vanno riscritti e approvati da
  un legale: segreto professionale, e trasferimento extra-UE se non si usa Vertex in UE.
- Budget, solo come ordine di grandezza da misurare in fase 2 sui token reali: 0,10–0,40 € per richiesta. Con 20
  avvocati, 30 richieste al giorno e 22 giorni, fa circa 1.300–5.300 € al mese. Sonnet dimezza la cifra.

## Piano e verifica

### 9. Fasi: una variabile alla volta
- **F0**, subito e in parallelo: le decisioni del §8, il livello iniziale, l'account.
- **F1, il confine**:
  - `kit/personal_data.py`, `boundary/outbound.py`, pseudonimizzazione e reidentificazione in streaming;
  - banco delle fughe con 500+ richieste e fascicoli sintetici;
  - nessuna chiamata a Claude con dati reali prima che il banco passi.
- **F2, il cervello dietro interruttore**:
  - `kit/claude.py` e gli strumenti del §3;
  - il lettore resta il 27B, così si cambia una sola cosa;
  - misure: on5, fascicolo_e2e, analysis_e2e e continuity su dati sintetici; qualità, primo testo, costo per
    richiesta; Opus contro Sonnet; livello 0 contro livello 1.
- **F3, il 9B**: bake-off, sostituzione del 27B come lettore, prova di carico con 20 avvocati simulati.
- **F4, pilota**: 1–2 studi con il loro consenso, poi tutti. Il 27B resta in riserva.

### 10. Cosa smentirebbe questo RFC
- Un identificativo nel registro di ciò che esce: la fase si ferma finché il banco non torna a zero.
- Qualità sotto la produzione attuale sulle stesse suite: non si rilascia.
- Con 20 avvocati simulati, primo testo oltre 8 s al p95 o code oltre 30 s: la stima del §6 è sbagliata e si rivede.
- Costo misurato oltre il budget deciso in F0.

## Alternatives
- **Tutto a Claude, documenti compresi**: qualità massima, ma viola il requisito.
- **Solo locale, con un modello più grande**: 16 GB non bastano (scansione 18-11), e si resta a 4 avvocati.
- **Hardware nuovo** (seconda GPU o 48 GB): ortogonale a questo RFC, possibile più avanti.
- **CLI o Agent SDK**: vedi §4.
- **Managed Agents**: ciclo e sandbox stanno da Anthropic, quindi il fascicolo dovrebbe stare lì. Respinto.
- **Pseudonimizzazione solo con il modello**: un nome mancato è una fuga. Per questo regole prima e dopo.

## Decision
Proposta. Aspetta l'utente su quattro punti: livello iniziale del confine, Anthropic diretto o Vertex UE, budget,
via libera legale. Nessun codice in produzione prima che F1 passi.

## Consequences
- Il servizio dipende da un fornitore esterno: interruttore e modalità ridotta sono obbligatori, non facoltativi.
- Al rilascio vanno aggiornati il dossier Architettura (admin-tools/src/architecture.js) e l'informativa.
- rfc/039: il filtro d'ingresso passa a Claude sul testo pseudonimizzato; la voce resta il fallback.
- rfc/025, rfc/032 e rfc/033 (verticalizzazione del 27B) sono superate per il modello che scrive; restano valide per
  il lettore.
- Rischio residuo al livello 1: fatti unici possono identificare una persona anche senza nome. Si accetta solo con
  il parere legale.

## Addendum 20-11: the Ultra subscription is not an allowed channel; its API credits are
The user asked to run everything through the CLI or Agent SDK, authenticated with the studio's Ultra plan
($200/month, ex Max 20x). Official sources, read on 20-11:
- code.claude.com/docs/en/legal-and-compliance says Anthropic does not permit developers "to route requests through
  Free, Pro, Max, or Ultra plan credentials on behalf of their users". Developers using the Agent SDK "should use API
  key authentication". Enforcement can come "without prior notice".
- The Agent SDK overview says it is governed by the Commercial Terms, and that "claude.ai login or rate limits" are not
  allowed for products.
- The Consumer Terms (EEA) forbid three things: making the account available to others (§2), automated access except
  with an API key or where explicitly permitted (§3.7), and commercial or business use (§11).
- Consumer plan data handling: no DPA; Anthropic is the controller; model training is on unless opted out; chats
  flagged for safety review are kept for up to 2 years.

The consequence is that 20 lawyers behind one subscription risk a suspended account, which takes the whole service
down, and a GDPR and professional-secrecy problem.

The allowed path with what the studio already pays: Ultra includes $200/month of API credit, claimed by linking a
Claude Console organization in claude.ai Settings > Billing.
- The credit covers the Messages API, Batches, Managed Agents and the Agent SDK run with an API key from that
  organization. It does not roll over.
- It does not cover interactive Claude Code, nor Bedrock, Vertex or Foundry, so EU residency through Vertex would be
  billed separately.
- Beyond the credit, usage is pay-as-you-go on the Console, never charged to the plan.

Surface: the Agent SDK with that API key, not the `claude -p` CLI. It is the same Claude Code harness, plus typed
messages, hooks (PreToolUse is where `boundary/outbound.py` enforces the boundary) and in-process tools. Its built-in
tools (Bash, Read, Write, Edit, WebFetch) must stay disabled, with only our tools allowed. The interactive CLI with the
Ultra login stays the development tool of whoever owns the plan.
