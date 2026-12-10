# RFC 114 — Il turno si scrive dall'alto in basso: testo di Claude in streaming, bozza del 9B dal vivo

> Status: **ACCEPTED** · in production 10-12-2026: server ebb085f5905a with agent_providers 0.6.0 (Daylex 0620af7),
> client v0.1.0-b5201 (Daylex 93d21b5 + 3af1ef4) · Classification: **LTS REQUIRED**

## Release criterion
observable behaviour · public contract (an additive `draft` event; `agent_providers` 0.6.0, `converse(on_text=)`)

## Context
The owner's review of b4801 (2026-12-10):
- **The turn's work line sits on top.** The texts and cards then grow under it. A turn should read like a coding
  agent's: every new piece goes below the last, and the live line is at the bottom.
- **Claude's reply arrives all at once.** The worker sends `{"reply"}` only when the conversation ends. The app
  already types out `text` deltas (rfc/040).
- **A 9B document appears only when finished.** `kit/llm.py` already streams the tool call's arguments
  (`ToolArgs`, every 600 chars), but the scheduler turns them only into «circa N parole».
- **Sources are repeated.** Each READ task sends its own evidence event, so one turn showed four «Fonti e riscontri».

## Proposal
1. **Chronological turn** (app, `ConversationPresentation.arrange`).
   - Within a turn, messages are shown in arrival order.
   - Each plan step is a row of its own. It appears the moment it starts, with a spinner, then a check and its time
     (`TurnProgress` adds and updates it).
   - The turn's line is always last:
     - while running: what is happening now, the elapsed time, and the steps not yet started;
     - once done: «Fatto in …», which opens onto the operations.
   - Norms and sources come once the turn is over, above that line. There is one card of each per turn: a new
     evidence event or norms card of the same turn is merged into the first.
2. **Claude's text streams** (module, worker, conductor).
   - `ClaudeCodeLogin.converse(..., on_text=)`. The child asks the SDK for partial messages and writes
     `{"text": piece}` for each top-level `text_delta`. The parent hands each piece to `on_text` before the next
     call or the report. The answer is still returned whole.
   - The worker relays the pieces as `{"text"}` lines.
   - The conductor sends each piece to the app as a `text` event. It records a segment's paragraph fingerprints (the
     `said` note) when the segment closes, that is at the next call or at the end. A missed fingerprint fails safe:
     the paragraph becomes UNSEEN.
   - The final `reply` is sent only if streaming did not already show it (a worker without streaming).
3. **The 9B's document, live** (server `agent/drafts.py`, protocol, app).
   - `ToolArgs` now comes every 96 chars.
   - A call that writes text (`WRITES_TEXT`) is read so far with a tolerant JSON parser and rendered as Markdown:
     title, pages, headings, paragraphs, lists, tables.
   - It is sent as `{"type":"draft","name","text","reset"}`. With `reset` the text replaces what is shown; without
     it, the text continues it.
   - Like the rest of the 9B's work, it goes only to the app, never to Claude.
   - The app shows a card that writes itself, pinned to its last line. When the call arrives, the card gives way to
     the document's card. A draft never applied stays as one line: «Bozza non applicata».
   - Apps that do not know `draft` skip it (`_ => null`).

## Alternatives
- **The draft live in the editor panel.** That means applying partial calls to the document model: undo, saving and
  the panel's PDF render all see documents that are not valid. Rejected for now.
- **Whole draft text in every event.** About 5 MB for one long document. Rejected: pieces, `reset` only when the
  rendering changes what was already sent.

## Decision
Proposal 1–3, in one patch. Release and deploy need the owner's OK, as always.

## Consequences
- Old chats keep rendering: their single progress message is the closing line.
- `PROGRESS_CHARS` 600→96 makes the args scanner run 6× more often. It is linear and regex-driven, about 1 ms on a
  40k document.
- Text Claude writes between calls is now shown too, as its own message in the flow.
- The planner worker passes `on_text`, so the deploy must install agent_providers 0.6.0 with the server (the lock
  pins it): with 0.5.0 every Claude turn fails.
