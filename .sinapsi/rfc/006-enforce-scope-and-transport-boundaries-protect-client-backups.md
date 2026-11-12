# RFC 006 — Enforce scope and transport boundaries; protect client backups

## Problem
PaperAgent's Italian legal scope is prompt-only; a recorded eval answered an unrelated recipe request.
The app accepts remote HTTP with a bearer key.
The rebuild script stores a plaintext archive of client case files inside the project tree.

## Evidence
`context.py` has the legal-only rule, but `gates.py` checks tool calls, not input scope.
`evals/BASELINE.md` records one `fuori_ambito` failure and a 4/4 recheck.
`http_agent_client.dart` accepts `http` for any host.
`deploy/rebuild.ps1` names the backup content and writes `paperagent-backup/state.tgz`.

## Decision
Reject clearly unrelated requests at the API edge with a normal stream reply.
This happens before attachment ingestion or model consultation.
Preserve legal follow-ups and requests with a document or case context.
Mark file and source text as untrusted data in the single system prompt.
Accept HTTP only for loopback development endpoints in the desktop client.
Move state backups to a per-user folder and encrypt them with Windows DPAPI.
Migrate the existing plaintext archive after verifying decryption.
The backup remains recoverable on the same Windows identity.

## Alternatives rejected
A blanket keyword allowlist would reject legal follow-ups and novel legal terminology.
Prompt-only scope already failed.
Passwordless AES encryption or plaintext relocation would not protect the backup.
Changing the server's public protocol or existing key format is unnecessary.

## Failure and proof
Scope false positives must be limited by contextual bypass.
A transport error must reject the insecure URL before sending the key.
A failed backup encryption or verification must leave the source archive intact.
Verify with focused tests, PowerShell parsing and a backup encryption roundtrip.
Do not deploy as part of this patch.

## Follow-up: unsupported output formats
An observed Excel request ran through all 12 model steps instead of naming the missing tool.
The registry exposes `export_pdf` and document editing, with no spreadsheet export.
Before model admission, recognize explicit requests for an Excel/CSV output and return a normal stream reply.
If a model calls an unknown tool twice without producing work, stop with a capability error.
Requests using an Excel attachment as input to a legal document remain eligible.
Prove these cases with a stream test that never calls the model and a loop-stop test.

## Revised capability routing
The Excel keyword filter is too narrow and is withdrawn.
A bounded structured model call reads the live tool registry and decides supported, unsupported or uncertain.
Only unsupported returns a short capability refusal; uncertainty continues to the agent.
An optional separately configured small model handles this call; without it, the existing model uses one short call.
A missing or failed classifier fails open so legal work is never rejected due to classifier availability.
The classifier sees the request and minimal conversation metadata, not full client documents.

## Gemma deployment finding
The production GPU host has only the Qwen3.8 weights in PaperAgent's model directory.
The `ggml-vocab-gemma-4.gguf` file is a 15 MB tokenizer fixture in the llama.cpp source, not a usable model.
No Gemma service listens on loopback.
`deploy/bootstrap.sh` deletes every model file except the configured Qwen weight on each rebuild.
Stop that deletion before adding a small Gemma model, so a later rebuild preserves it.
The actual Gemma variant, weight path and service endpoint must be identified before enabling `CAPABILITY_LLM_URL`.

## Final routing correction
The main agent, with the complete request and live tool schemas, decides whether it can act.
The capability classifier no longer runs before every request.
After the main agent calls a nonexistent tool, the short classifier may confirm a missing capability.
The existing deterministic gate stops a second nonexistent tool call without applied work.
The static legal-scope check remains a safety boundary for unmistakably unrelated requests.
This avoids an extra model call on normal requests and keeps the primary judgment with the main model.
