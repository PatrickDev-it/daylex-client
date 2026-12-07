# ADR 023 — Private execution uses closed receipts for personal Opus chat

Accepted under RFC 058.

## Decision
Derive public facts from private executor evidence and editor acknowledgements on the dedicated host.
For a field edit, also verify its effect against the request snapshot.
The isolated SDK worker rebuilds the report request from a closed enum.
Personal chat requires an Opus assistant message. Verify its reported model in the SDK response.
Check every selected sentence against its fact at both boundaries.
Render private findings separately and display a transport error when the cloud report is unavailable.

## Evidence
The dedicated integration run used an isolated HTTP service, the deployed code and the live planner socket.
The editor simulator confirmed creation and substitution, then denied the following substitution.
Opus delivered a validated report on all three turns. The denied write left the document intact.
