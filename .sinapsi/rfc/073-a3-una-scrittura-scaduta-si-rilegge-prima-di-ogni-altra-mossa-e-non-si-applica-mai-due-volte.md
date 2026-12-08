# RFC 073 — A3 una scrittura scaduta si rilegge prima di ogni altra mossa e non si applica mai due volte

> Status: **ACCEPTED** (08-12, l'utente: «correggere A6 e A3») · Classification: **LTS REQUIRED**

## Release criterion
Comportamento osservabile del server; nessun cambio di protocollo con l'app.
- Una scrittura nel documento (strumento `MUTATING`) che l'app non conferma entro `tool_timeout_s` ha un esito
  **sconosciuto**, non fallito.
- Il server rilegge il documento con il proprio `read_document` prima che il modello possa fare altro.
- Le chiamate successive dello stesso messaggio non partono.

## Context
Revisione critica del 07-12. `Dispatcher._wait` (dispatch.py:345) risponde allo scadere
`{"ok": False, "summary": "L'app non ha restituito il risultato in tempo."}` e toglie il future, quindi un risultato
che arriva dopo viene scartato (`submit_tool_result` restituisce False). Ma l'app può aver già applicato la modifica,
o applicarla dopo. Le conseguenze:
- `_failed_before` blocca solo la chiamata identica: una variante con argomenti appena diversi passa e applica la
  modifica una seconda volta;
- a fine run (runs.py:937) una scrittura fallita non transitoria chiude la run come PARTIAL o STUCK anche quando la
  modifica c'è;
- il percorso di ripetizione sicura (`retry.py`: `transient_failure`, `unread_retry`, `retry_verified`) esiste, ma vale
  solo per un `effect: not_applied` dichiarato dall'editor.

## Proposal
1. Allo scadere, `_wait` risponde con `data: {"effect": "unknown"}` e un sommario che dice che l'esito non è noto.
2. In `run_tools`, dopo una scrittura scaduta:
   - le chiamate seguenti del messaggio ricevono «non inviata» e il loro future si chiude;
   - finiti i risultati del messaggio, il server fa la propria rilettura (`readback`).
3. `retry.settled` (nuova) decide l'esito dalla rilettura, confrontando i documenti senza gli `id` (`checks.without_ids`,
   spostata da `edit_delivery`):
   - il documento è com'era prima della scrittura → `effect: not_applied, retryable: true`: vale il percorso esistente,
     una sola ripetizione dopo una rilettura invariata;
   - il documento è come la scrittura lo lascia (rigiocata con `checks.apply`) → `ok: true`, la modifica è applicata;
   - altro, o una rilettura fallita → resta `unknown`.
4. Una gate rifiuta ogni scrittura dopo un esito `unknown`: il modello deve fermarsi e dire all'utente di controllare
   il documento. A fine run l'esito è PARTIAL o STUCK, come oggi per una scrittura fallita.

## Alternatives
- **Allungare `tool_timeout_s`.** È già di 900 s, e non cambia il fatto che l'esito non è noto.
- **Accettare il risultato tardivo.** La run è già andata avanti su un esito diverso: due verità sulla stessa chiamata.
- **Chiedere la rilettura al modello.** Il server la fa già da sé negli altri casi di ripetizione (runs.py:947), ed è
  deterministica.

## Decision
Accettata dall'utente il 08-12. Test: una scrittura scaduta poi trovata applicata, una non applicata (una ripetizione),
una cambiata da altro (nessuna scrittura dopo), e le chiamate dello stesso messaggio non inviate.

## Consequences
- Una scrittura `MUTATING` scaduta costa una rilettura. Se anche la rilettura scade, la run si ferma senza altre
  scritture.
- Le esportazioni scadute (fuori da `MUTATING`) restano fallite come oggi: non cambiano il documento, e una seconda
  esportazione chiede di nuovo dove salvare, senza corrompere nulla.

## Implementation notes (08-12, commit d30b36b)
- `retry.py`: `unanswered()`, `unsettled(call)`, `settled(document, calls)`, `NOT_SENT`, `UNSETTLED_NOTE`. Il
  confronto passa i tre documenti (prima, dopo, riletto) per la stessa `apply` e senza `id`.
- `dispatch.run_tools`: dopo una scrittura scaduta (anche dentro un riempimento di tabella) le chiamate seguenti del
  messaggio ricevono `NOT_SENT` e il loro future si chiude; poi `_settle` rilegge e riscrive il risultato della
  scrittura sia nella `Call` sia nel messaggio `tool` che il modello legge.
- Gate `Kind.UNSETTLED` prima di `DUPLICATE`; `_again` non ripristina dopo una scrittura non risolta.
- **In più rispetto alla proposta:** a fine run una scrittura non risolta dà `partial` anche senza `delivery_gap`
  (prima la run finiva `done` se il modello diceva «Fatto»). La correzione letterale scritta dal server
  (`field_replacement`) usa la rilettura già fatta da `_settle` invece di una seconda.
- Test: `tests/test_unanswered_write.py` (applicata tardi, non applicata con una ripetizione, cambiata da altro,
  letterale applicata e non applicata). `check.py --host trainer` verde: server 1809 passati, 19 saltati.
