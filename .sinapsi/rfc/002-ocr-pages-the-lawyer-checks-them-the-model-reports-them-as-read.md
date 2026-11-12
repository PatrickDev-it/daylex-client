# RFC 002 — OCR pages: the lawyer checks them, the model reports them as read

> Status: **ACCEPTED** (built and deployed 2026-10-26) · Classification: **LTS REQUIRED**

## Release criterion
Observable behaviour: fewer reflexive caveats on OCR'd figures, no fact lost. App contract unchanged.

## Context
- Every card line of an OCR'd attachment said "N pagine lette con OCR (cifre e nomi da verificare)" under
  "ATTENZIONE", and the system prompt said "se una cifra o un nome sembrano incoerenti, segnalalo".
- The model read both as an order to hedge every figure: "da verificare sull'originale" on correct numbers,
  and re-reads of pages it already had (one layer of the over-verification diagnosis, see rfc/001).
- The note is also the lawyer's warning: the app shows card notes as they are (agent_protocol.dart), the
  stored card keeps it, and runs.py counts OCR'd files by the substring "OCR".

## Proposal
- Keep the stored note (`_OCR_NOTE`) and the app contract as they are.
- In the model's card line only, render it calm and apart from the real warnings: "· nota: N pagine lette
  con OCR: riporta cifre e nomi come sono; segnala solo un contrasto tra due punti del fascicolo".
  Done at render time, so cards saved before benefit too.
- Prompt: "segnala una cifra o un nome solo quando due punti del fascicolo si contraddicono; altrimenti
  riportali come sono, senza riserve."

## Alternatives
- Prompt only (V2): caveated turns 9/18 -> 5/18, follow-ups 6/15 -> 5/15. Not enough alone.
- Card note only (V9): 4/18 turns, 2/15 follow-ups, 4 hedges.
- Drop the note: loses the lawyer's warning and the app/runs.py contract. Rejected.

## Decision
Both (V10). reread_e2e, 3 conversations x 6 turns, same server: caveated turns 9/18 (V0b) / 6/18 (V0c) ->
1/18; follow-ups with a caveat 6/15 -> 1/15; hedges 18 -> 1; follow-up median 22.6 s -> 17.5 s; facts 42/42
in every arm. Tests: tests/test_ocr_note.py (2 of 3 failed before the change).

## Consequences
- The model now reports OCR'd figures plainly; a genuine OCR misread surfaces only as a contradiction
  between two points of the case file, and the lawyer keeps the warning in the app.
- SYSTEM_PROMPT changed once: one prompt-cache warm-up after deploy.
- Follow-up: measure on real sessions (cachedTokens and caveat counts in the run log).
