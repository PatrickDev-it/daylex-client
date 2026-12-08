# RFC 072 — A6 un errore o una risposta incompleta del provider non è mai una risposta, e la sua ragione arriva al server

> Status: **ACCEPTED** (08-12: l'utente ha chiesto di correggere A6 per prima) · Classification: **LTS REQUIRED**

## Release criterion
Contratto pubblico di due moduli e comportamento osservabile del server:
- `agent_providers` 0.2.0 non restituisce mai come testo una risposta fermata dal budget di output, dalla finestra di
  contesto o da un filtro, né una risposta d'errore del login Claude Code. Ogni caso è un `ProviderError`.
- `bounded_planner` 0.3.0 tiene in `PlanningError.reason` una ragione sicura da registrare.
- Il server registra quella ragione nelle metriche della run e nel journal del worker. Non ripete una pianificazione
  che non può riuscire.

## Context
Revisione critica del 07-12, confermata leggendo il codice.
- **`Remote` non legge il motivo di stop.** Un testo tagliato da `max_tokens` (Anthropic), da `length` o
  `incomplete` (OpenAI) o da `MAX_TOKENS` (Gemini) torna come risposta valida. Lo stesso vale per un blocco di
  sicurezza.
- **`ClaudeCodeLogin` confonde errori e risposte.** Restituisce `""` quando `ResultMessage.is_error`, e altrimenti
  alza `RuntimeError` invece di `ProviderError`.
- **`Planner.plan` e `ReceiptReport.compose` cancellano la causa.** Riducono tutto a `PlanningError` con `from None`:
  è giusto per non far passare il contenuto, ma toglie anche la ragione sicura.
- **Nel server, `planner_worker.main` risponde `"{}"` a ogni eccezione.** Il processo principale legge `"{}"` come
  piano non valido.
- **L'effetto (incidente del 03-12).** Il limite d'uso del login è sembrato per ore un errore del modello:
  `model_error` e 0/256, scoperto solo contando `reportDelivered`.
- In Daylex una risposta troncata non diventava successo, perché il JSON tagliato non passa la validazione. Ma il
  contratto del modulo la dà come testo a qualunque altro consumatore, e il server non sa mai perché il piano manca.

Campi verificati il 08-12 sulle versioni fissate:
- claude-agent-sdk 0.2.188: `AssistantMessage.error`, `stop_reason`, `ResultMessage.is_error`, `api_error_status`,
  `subtype`;
- anthropic 2.13.0: `stop_reason`;
- openai 3.58.0: `status`, `incomplete_details.reason`, `finish_reason`;
- google-genai 3.6.1: `FinishReason`, `prompt_feedback`.

## Proposal
1. **`agent_providers` 0.2.0.**
   - `Failure` aggiunge `TRUNCATED` e `REFUSED`:
     - `TRUNCATED`: la risposta non è finita (budget, finestra di contesto, un motivo di stop non noto come finale);
     - `REFUSED`: un filtro del provider o un rifiuto del modello.
   - Ogni formato traduce il proprio motivo di stop; un motivo assente vale come risposta finita (server compatibili).
   - `ClaudeCodeLogin` alza sempre `ProviderError`. Il processo figlio risponde con un oggetto JSON
     (`answer` o `failure`), e qualunque altra uscita vale `UNAVAILABLE`. La mappatura è:
     - `authentication_failed`, 401 e 403 → `CREDENTIAL`;
     - `rate_limit`, `billing_error` e 429 → `RATE_LIMIT`;
     - `max_tokens` → `TRUNCATED`; `refusal` → `REFUSED`;
     - testo vuoto → `EMPTY`.
2. **`bounded_planner` 0.3.0.**
   - `PlanningError(message, reason)`: la ragione è un valore di `Cause` (`vocabulary`, `timeout`, `invalid`,
     `transport`), oppure il valore di un `StrEnum` che l'eccezione del trasporto porta in `reason`.
   - Il modulo resta senza import da `agent_providers`. Il contratto è il duck typing documentato nel README.
3. **Server.**
   - `planner_worker` risponde `{"error": ragione}` e scrive la ragione sullo stderr, quindi nel journal.
   - `mirror` trasforma quella risposta in un'eccezione con la ragione.
   - `prepare_work` scrive `plannerFailure` e non ripete per `credential`, `rate_limit`, `refused` e `profile`.
   - `report` scrive `reportFailure`.

## Alternatives
- **Restituire il testo troncato con un flag.** Rompe il contratto "una risposta è intera" per chi non legge il
  flag.
- **Importare `agent_providers` in `bounded_planner`.** Lega due moduli pensati separati (rfc/061).

## Decision
Accettata dall'utente il 08-12 (A6 prima delle altre correzioni). Si misura con i test dei moduli e del server, e su
`check.py --host trainer`.

## Consequences
- I consumatori che prendevano il testo troncato ricevono un errore. È l'intento, ed è scritto nella nota 0.2.0 del
  README.
- Un nuovo motivo di stop di un provider vale `TRUNCATED` finché non viene classificato: fallisce in modo visibile,
  mai in silenzio.

## Implementation notes (08-12, commit 072624c moduli, f49c464 server)
- **Protocollo del figlio.** Il processo figlio di `ClaudeCodeLogin` non classifica: scrive i fatti in JSON
  (`model`, `error`, `result` con `error`, `status`, `stop`, `text`) e il genitore li giudica con le stesse regole di
  `Remote` (`_failure`, `_stopped`). Un'uscita non zero o un JSON diverso vale `UNAVAILABLE`.
- **Niente journal.** L'unità `daylex-planner@` ha `StandardError=null` di proposito. La ragione viaggia quindi nella
  riga di risposta `{"error": ragione}` e finisce nelle metriche della run (`plannerFailure`, `reportFailure`).
- **Ragioni del worker.** `WorkerReason`: `profile`, `request`, `worker` (risposta vuota o ragione fuori formato).
  `PlanningError` relayed dal trasporto mantiene la propria ragione.
- **Ragioni definitive** (`LASTING`, nessuna seconda richiesta): `credential`, `rate_limit`, `refused`,
  `vocabulary`, `profile`, `request`. Un test le lega alle ragioni che qualche livello dà davvero.
- Verifica: `check.py --host trainer` verde (moduli 20, 11, 18, 220; server 1804 passati, 19 saltati).
