# RFC 117 — Runs that outlive their connection, and the chat the app draws itself

> Status: **BUILT** (verified on the trainer and in the app's tests, not released) · Classification: **LTS CRITICAL**

## Release criterion
Public contract (a header, two endpoints, a response header) and observable behaviour of the chat and of exports.
Released when: a run survives a dropped connection and the app picks it up where it left; Stop ends a run at
once; an app that sends nothing new runs exactly as today; the chat never moves what the user reads.

## Context
- A run lives as long as its HTTP response (app.py `start_run`): a network drop, a proxy idle cut or a laptop lid
  closed for a minute stops the run on the server. The user sees "stream broken" and loses the turn.
- Stop is the same signal as a drop: the server cannot tell them apart, so neither can be handled well.
- The chat is drawn by flutter_gen_ai_chat_ui 2.19.1. It takes the agent (`id: 'agent'`) for a user and scrolls to the
  bottom on every card; its list is keyed below the root, so every new message shifts the index of every older one
  and their state (an open card, a typed reply) is rebuilt; it prints about 60 debug lines per turn.
- An export the assistant asks for opens a save dialog, even in a chat that is not on screen, while the server waits
  up to 900 s for it.

## Proposal
1. **Resumable runs.** An app that sends `X-Run-Resume: 1` with `POST /v1/agent/runs` gets its run in a feed that
   outlives the connection (agent/feeds.py): every NDJSON line is kept in order, the response carries `X-Run-Id`.
   - `GET /v1/agent/runs/{sessionId}/events?run=<id>&after=<n>`: the lines after the n-th, then the live ones.
     404 when the run is no longer there (ended past its grace, replaced, another caller).
   - A feed nobody reads is stopped after `RESUME_GRACE_S` = 120 s; an ended feed is kept as long, for the last lines.
   - `POST /v1/agent/runs/{sessionId}/stop` `{"run": id}` stops it at once. A new run on the same session stops the
     one before it before taking capacity.
   - Without the header nothing changes: a drop stops the run, as installed apps expect.
   - The app counts the complete lines it parsed; on a transport error (not a Stop) it asks for the rest for up to
     the grace, retried after 1, 2, 4, 8 then every 15 s, and the turn goes on. A line it cannot parse is asked for
     once more from the same index. Tool calls are never run twice: the lines after n are new.
   - The app sends Stop whenever it lets a named run go: the user's Stop, and a run it ends as failed.
2. **The chat the app draws.** `ChatLog` (our ChangeNotifier) replaces `ChatMessagesController`, `Transcript`
   replaces `AiChatWidget`. The package stays only for its two data types, `ChatMessage` and `ChatUser`.
   - Two slivers around a centre: the turns finished when the chat opened above it, newer ones below. A new message
     never shifts the index of an older one; items are keyed at the root and found by key.
   - Following the bottom is a scroll physics (`adjustPositionForNewDimensions`), applied in the same layout pass;
     a scroll by the user stops it, a button or a sent message resumes it. Nothing above moves while text grows.
   - A card the user opened or closed keeps that state when it scrolls away and back (kept alive while it differs
     from how it is drawn by default; PageStorage would share one slot between nested cards).
3. **An export the assistant asks for has no dialog.** It is written in the user's Downloads folder under a free
   name (`Atto.docx`, `Atto (2).docx`), and its card opens it or shows it in its folder; only where there is no
   such folder is the user asked. An export the user starts asks for a location first, then waits for the review,
   which is shared with the review of that very version.

## Alternatives
- Raise the idle limits: a drop still kills the run. A queue of the whole run in the app: the server still stops it.
- Pin the package and patch its list: its classification and keying are internal, any update brings them back.
- Keep the dialog for the assistant's exports when the chat is on screen: two behaviours for one action.

## Decision
Proposal 1-3, in one patch with the fixes that need no boundary (composer, undo, plan rows, live draft, export
names and feedback, strings, document language, performance).

## Consequences
- A run nobody reads costs its slot for up to 120 s; it still counts in its holder's capacity.
- Memory: a feed keeps its lines (text deltas and pings) until it is forgotten; one run is a few hundred KB at most.
- The package can go entirely once `ChatMessage` and `ChatUser` are ours: a later patch, no behaviour change.
- Timing metrics of a resumed run cover the first connection only.
- Rollback: the server without feeds.py ignores the header and the app's resume finds 404, the turn ends as today.
