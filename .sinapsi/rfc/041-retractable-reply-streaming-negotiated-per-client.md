# RFC 041 — Retractable reply streaming, negotiated per client

> Status: **PROPOSED** · Classification: **FUTURE RELEASE**

## Release criterion
Public contract: a new event type and a client capability. Observable behaviour: shown text can be withdrawn.

## Context
- rfc/040 streams only text that passed the checks on its prefix. A sentence is never retracted, so a check that fails
  later stops the stream (`held`); the rest waits for the whole reply's repair.
- Live 2026-11-12 14:33 (run 634f8e): 25 pieces were shown, then `reply_provenance` held the rest. The repaired
  continuation followed the shown text. Nothing wrong was shown, but the first text took 40.6 s, after 8 readings.
- The installed app ignores unknown event types (`http_agent_client.dart`: `_ => null`). A `retract` event sent to it
  would leave the withdrawn text on screen, with no error. Clients installed on lawyers' machines cannot be assumed
  to update.
- The `streamIdleLimit` comment in that file still says the server "streams while the model writes". The contract text
  is older than both rfc/040 and this RFC.

## Proposal
1. The client declares `X-Client-Capabilities: retract` (or a protocol minor version). Without it, the server keeps
   rfc/040 behaviour exactly. This makes it a negotiated extension, not a break.
2. The new event `{"type":"retract","from":<offset in the shown reply>,"reason":<check name>}`. The client removes the
   text from `from` and shows a neutral marker ("rivedo questa parte").
3. With the capability, the probe may show sentences before their check returns. A failed check retracts from the
   first failing sentence; the repair continues from there.
4. Telemetry: `retracted` (count, check names). Never the text.

## Alternatives
- **Keep rfc/040 only** (default today). Safe, already measured: first text 3.2-10.9 s on ordinary questions. The cost
  remains on long, evidence-heavy runs.
- **Send `retract` to every client.** Rejected: old clients would show retracted legal text as if it were valid.
- **Bump `protocolVersion` to 2.** Too strong: the server refuses mismatched versions, so every installed app would
  stop working.

## Decision
Not decided. Prerequisites:
- measure how often `held` fires in production with rfc/040 (runs.jsonl `held`, `streamed`);
- an app release that implements the capability, the event and a widget test;
- a legal review of whether a visibly withdrawn sentence is acceptable to lawyers.

## Consequences
- Removes the wait of held runs, for new clients only.
- Shown-then-withdrawn text is a new failure mode. It needs the marker, a log of each withdrawal, and an eval where
  a provenance failure happens mid-reply.
- Two streaming modes to keep tested until the old clients age out.
