# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (101 lines, ~4086 tokens) to archive/session-0022.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0022.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-20T14:39 -->
## 2026-11-20T14:39 — Admin "Nuova chiave": the replaced key vanished unseen (delivered before the panel closed); fixed and tested locally, NOT published

Goal: the user reported that creating a new key in the admin does not hand it over ("non te lo dà quella nuova").
Cause, reproduced: UserPanel.run('rotate') called changeAccess, which delivered the key (state.issued), then closePanel() navigated back; App.vue clears issued on every route change (watch on route.fullPath, there since b47b4ca so a key never survives a Back), so the "La chiave è pronta" window was wiped before it rendered. New-user creation worked because ProfilePanel closed first and delivered after.
Fix (Daylex repo, admin-tools, scratchpad clone on main at eec8a35, uncommitted): actions.js gains closeWithKey(result,name) = await closePanel() then deliverKey; changeAccess returns the result instead of delivering; UserPanel (rotate) and ProfilePanel (new user) both use closeWithKey, so the ordering rule lives once. Route watch kept.
Test: navigation.spec "a replaced key opens for copying, even though replacing it closes the user panel". It creates a person, rotates, expects the dialog with a dlx_ key different from the first, the key still there after the 5 s poll, close returns to the person's card, deletes the person. It failed before the fix at "La chiave è pronta" toBeVisible.
Verified: node build.mjs (14 files); full Playwright 113/114 in three browsers, the only failure being the known environmental WebKit secure-cookie test; after normalising LF and rebuilding, navigation+experience 47/48 (same failure).
Open: commit + push + manual publish to admin.daylex.it await the user's OK (outside the explainer area).

<!-- sinapsi:entry 2026-11-20T20:49 -->
## 2026-11-20T20:49 — rfc/050 proposed: Claude as the brain, a local 9B as the only reader of documents, one outbound boundary, 20 preview participants on the same GPU; nothing built

Goal: the user asked for a plan to move Daylex to Claude, which understands, orchestrates tools, holds a large context and checks the work. Documents and sensitive data must pass only through a local 9B model, and the same hardware must serve at least 20 preview participants. The feedback behind it: the 27B is not smart or fast enough and serves only 4.

What was done:
- Read the instructions, the handoff, rfc/049 and the Architettura dossier (admin-tools/src/architecture.js, the 27 parts).
- Loaded the claude-api skill for the facts:
  - models and prices: Opus 5.5 $4/$20, Sonnet 5.5 $2/$10, both with 1M context;
  - ZDR: Opus/Sonnet 5.5 yes, Fable 5.1 no;
  - inference_geo offers only us/global; Vertex AI has core features but no fallbacks;
  - the MCP connector needs a server reachable from the Internet.
- Located the single model seam:
  - Scheduler.generate/structured (agent/scheduler.py) over LlmClient (kit/llm.py), called by runs, pipeline, hooks, scope and semantic_audit;
  - the personal-data detectors: _SENSITIVE in agent/web_search.py, plus agent/checks.py.
- Wrote rfc/050 via new_doc and write_doc:
  - three roles: Claude the brain, the 9B the reader, code the guarantor (boundary/outbound.py, the only importer of anthropic);
  - a data table by category, with boundary levels 0 and 1 as a decision point (the literal request means level 0);
  - layered pseudonymisation, rules then 9B NER then rules, and re-identification by code in the stream;
  - Claude tools: interroga_fascicolo with deterministic verbatim quote checks, verifica_affermazione;
  - Messages API inside our loop, not the CLI or Agent SDK (their built-in tools touch the disk, and a subscription cannot serve third parties);
  - a capacity estimate, a fallback switch BRAIN=local|claude, non-technical prerequisites (DPA, ZDR, Vertex EU, rewriting the "no data to external AI" promise, a budget of ~1.3-5.3 k€/month), phases F0-F4 changing one variable at a time, and falsification tests.
- I tried to preview the RFC file through a .sinapsi path with python. Auto mode denied it, correctly: never open .sinapsi by path. I resent the content via write_doc instead.

Verification: none of this is measured. The capacity, latency and cost figures in rfc/050 are labelled estimates, and the F1-F3 tests are where they get proved or disproved.

Open:
- The user decides the boundary level, Anthropic direct vs Vertex EU, the budget and the legal OK.
- Proposal section is 1754 vs 1600 target after one split: report-only, left as is.
- The key-rotation fix is still awaiting OK (see the handoff).

<!-- sinapsi:entry 2026-11-20T20:55 -->
## 2026-11-20T20:55 — Research: running preview sessions through the Claude Ultra subscription login is outside Anthropic's terms; the allowed route is Ultra's $200/month API credit plus the Agent SDK with an API key (rfc/050 addendum)

Goal: the user asked to run the rfc/050 Claude brain only through the CLI or Agent SDK on the server. It must authenticate with their Claude Ultra plan and stay authenticated permanently. They asked for deep online research and a choice between the CLI and the Agent SDK.

Research:
- Web searches, plus three web-fetch agents reading official pages: code.claude.com legal-and-compliance, the Agent SDK overview and authentication pages, anthropic.com Consumer Terms, the privacy policy and Privacy Center retention, the Commercial Terms, and the support articles on Ultra, monthly API credits, and Claude Code with Pro/Max/Ultra.
- Legal-and-compliance page: Anthropic does not permit developers "to route requests through Free, Pro, Max, or Ultra plan credentials on behalf of their users"; developers using the Agent SDK should use API keys; enforcement is possible without notice.
- Agent SDK: governed by the Commercial Terms; claude.ai login and rate limits are not allowed for products.
- Consumer Terms (EEA): no sharing the account (§2), no automated access except with an API key or where permitted (§3.7), no commercial use (§11).
- Consumer data: no DPA, Anthropic is controller, training is on unless opted out, flagged chats are kept up to 2 years.
- setup-token gives a one-year OAuth token in CLAUDE_CODE_OAUTH_TOKEN. It is technically possible, but not for this use.
- Ultra is the renamed Max 20x: $200/month, 10x Pro weekly usage, no 5-hour limit once verified. It includes $200/month of API credit, claimed by linking a Console organization in Settings > Billing.
  - Covers: Messages API, Batches, Managed Agents, and the Agent SDK with an API key.
  - Does not cover: interactive Claude Code, Bedrock, Vertex, Foundry.
  - Does not roll over.

Decision recorded:
- rfc/050 gained an addendum: the Agent SDK with the Console API key, built-in tools disabled, the boundary enforced in PreToolUse and our tools; the CLI login stays a development tool.
- Subscription forwarding was declined, with the sources.

Verification: these are documentary findings, quoted from the official pages above. Nothing was built.

Open:
- The user must link the Console organization to claim the credit, and decide on paying beyond $200/month.
- rfc/050 is now 4504 tokens against a 4000 target (Proposal section 1754/1600). Not compressed in this patch; next RFC edit should fold §4 into the addendum.

<!-- sinapsi:entry 2026-11-20T21:02 -->
## 2026-11-20T21:02 — rfc/050 channel clarified: dev phase with dummy data; invited preview sessions via the Ultra API credit, owner's dev runs via setup-token; Agent SDK lockdown and no-persistence settings researched; concealment from Anthropic declined

The user clarified the context:
- Development preview with synthetic data and consenting participants.
- They asked that nothing reaches Claude, that nothing (chats, documents) is saved, and that Anthropic "does not notice" preview account use.

Declined: designing concealment of multi-user use from Anthropic. The account-sharing ban holds regardless of payment or data. Detection would suspend the Ultra account, which is also the owner's dev tool. It is also unnecessary: Ultra's $200/month API credit covers these tests legitimately.

Researched via a web-fetch agent (code.claude.com agent-sdk/python, data-usage, cli-reference, env-vars, authentication):
- ClaudeAgentOptions: tools, allowed_tools (auto-approve, does not restrict), disallowed_tools (a bare name removes the tool; "*" removes all), permission_mode, can_use_tool, hooks (PreToolUse, UserPromptSubmit), setting_sources=[], create_sdk_mcp_server/@tool, strict_mcp_config, cwd, env, max_turns, system_prompt string, max_budget_usd.
- Persistence: transcripts go to ~/.claude/projects in plaintext for 30 days by default. CLAUDE_CODE_SKIP_PROMPT_HISTORY=1 skips transcripts and prompt history in any mode; --no-session-persistence covers print mode; CLAUDE_CONFIG_DIR relocates state; claude purge cleans up.
- Telemetry: DISABLE_TELEMETRY, DISABLE_ERROR_REPORTING, CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC (a presence flag), CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY, DISABLE_FEEDBACK_COMMAND. /feedback transcripts are kept 5 years.
- Retention: consumer is 30 days with training off, 5 years with it on. Commercial/API is 30 days with no training. ZDR for Claude Code exists only on Enterprise.
- Credentials: ANTHROPIC_API_KEY beats CLAUDE_CODE_OAUTH_TOKEN, and in -p mode it is always used when present.

Plan given to the user:
- Same Agent SDK code. The server's preview runs use the Console API key; the owner's dev scripts use the setup-token.
- Lockdown and no-persistence settings as above.
- Our side: operations question text off, fascicoli on tmpfs with a short TTL, the app keeps the history.

Verification: documentary only; nothing built.
Open: the user's OK to start F1 code, linking the Console organization, and putting the API key in deploy/*.env on the host.

<!-- sinapsi:entry 2026-11-20T21:23 -->
## 2026-11-20T21:23 — Security audit 20-11 (read-only): WhatsApp send without approval and a server-controlled export path in the client; a 400-byte DOCX and 200 MB uploads exhaust the server; nothing changed

Goal: the user asked how the project looks today and what its vulnerabilities are. Read-only audit; no file in the repo changed.
Scope: server auth and routes (app.py, access.py), the admin console (operations_api.py), deploy (Caddyfile.in, systemd units, install.sh, backup.py), web_search, git history for secrets. Two subagents reviewed the case files (casefile/, ingestion, protocol) and the Flutter client (src/client).
Verified by me:
- tools.py:263 whatsapp_send_message has the default requires_approval=False. tool_runner.dart:99 asks for approval only when the spec says so, so the model, or a prompt injection in a document, can send WhatsApp messages as the account owner with no click (needs WhatsApp paired). whatsapp_status starts the bridge even if it was never enabled.
- action_cards.dart:30-33 ExportCard takes props['path'] from the event and calls File(path).existsSync() in build(). A UNC path makes Windows authenticate over SMB (NTLM hash leak, zero click). "Apri" launches the file through launchUrl.
- ooxml.py:19 is quadratic on nested <w:p> in a cell. A reproduction (scratchpad nested_p.py) gave 2000 = 0.62 s, 4000 = 2.32 s, 8000 = 9.01 s from a 402-byte zip. Ingestion has 2 non-killable threads (kit/ingestion.py:8), so two such files block uploads from all preview sessions.
Reported by the subagents, not reproduced by me:
- UploadRequest.data has no max_length and is decoded inline before the 40 MB check, with no per-holder gate: OOM risk with MemoryMax=8G (estimated).
- No disk quota; operations.sqlite on the same disk.
- Delete is not erasure: card and name kept, no secure_delete, 14 days of backups, account delete does not purge case files.
- In release builds ~/.paperagent/server.json can redirect the key to another host.
- Client data is plaintext with no restricted permissions.
- PDFium runs in-process (suspected).
Found sound:
- Auth: 256-bit keys, sha256 hashes, compare_digest. Tenant scoping is holder/session with sha256 directories, so no path traversal. SQL is parameterized.
- systemd: DynamicUser, ProtectSystem=strict, empty capability set; services bind 127.0.0.1 or a UDS.
- Admin: __Host- cookie with HttpOnly, Secure and SameSite=Strict, Origin check, hashed CSP, login rate limit, 64-hex token.
- No secrets in git history (git log -G on token patterns: no hits).
- Client: OS vault, no cert overrides, Ed25519-signed updates, CI actions pinned by SHA.
Open, on the host: whether ADMIN_HOST is set; if not, /admin is on the public api.daylex.it. web_search filters CF, IBAN, email, phone and address, but not personal names.

<!-- sinapsi:entry 2026-11-20T21:46 -->
## 2026-11-20T21:46 — WhatsApp removed from server and client; the export card now touches only PDFs the app wrote itself (audit points 1-2), tested locally, NOT committed

Goal: the user asked to remove WhatsApp support and the bridge for good, then fix audit point 2 (ExportCard trusting a path it did not produce).
Server worktree scratchpad/server, branch security-server-20261120 from 816aa39:
- tools.py: whatsapp_status/find_contact/send_message and WHATSAPP_TOOLS removed. The gate refuses unknown names, so this alone cuts whatsapp_* off from the installed b2001.
- context.py: the system prompt loses the WhatsApp bullet and "nomi dei contatti". This is a prompt change.
- Tests and evals adapted. A new test asserts that no tool and no prompt line mentions whatsapp.
Client worktree scratchpad/client, branch security-client-20261120 from bad98b4:
- Deleted: the bridge (Node), whatsapp_bridge.dart, pairing_overlay, macos-node.sh and check_macos_runtime.sh.
- Cleaned: the settings section, app_shell overlay, ToolRunner, appToolSpecs, 10 l10n keys, qr_flutter, release.yml, package.py, windows-smoke, build_macos.sh, README, PRODUCT and the site.
- New: retired_whatsapp.dart deletes the leftover WhatsApp Web session (APPDATA or ~/.config/Daylex/WhatsApp) at startup.
Point 2, three guards:
- UiComponents.fromAgent = all minus export_result and approval. AgentController._addComponent applies it to server ui events, and _ComponentFence applies it to ```ui: fences in the model's text.
- ExportedFiles (pdf_export.dart) is a persistent registry (exports.json, last 200). ExportService.export records each path it writes.
- ExportCard looks at, opens and reveals only registered paths. No UNC path is ever stat'ed unless the participant exported there.
Verified:
- server: ruff clean; pytest 1047 passed, 22 skipped; gen_dart --check current.
- client: analyze "No issues found!"; scripts/test.sh 388 passed, 3 skipped; test-web.py 6/6 on the Playwright Chromium.
- New tests export_origin_test (4) and retired_whatsapp_test (3). Neutralising each of the 3 guards makes its test fail (3 [E]).
- Goldens settings-1 and settings-1-dark were regenerated after checking the images. The only differences are the WhatsApp section gone and 18 to 15 tools.
- All files are LF.
Open:
- commit, push and both releases await the user's OK;
- the server needs an eval measurement first, because it is a prompt change;
- audit points 3-4 (DOCX, uploads) are untouched.

<!-- sinapsi:entry 2026-11-20T22:03 -->
## 2026-11-20T22:03 — rfc/051 proposed (formats: read everything, write md/txt/docx/xlsx/pdf-a/odf, each through its official validator); R0a DOCX hardening and the upload cap done locally with no per-user limit, NOT committed

Goal, in the user's words:
- no per-user limits (audit point 4);
- every file type a participant receives or asks for: md, txt, Excel, Word, PDF and the rest;
- every file compliant with the official formats (Microsoft apps, court rules).

rfc/051 (new_doc, PROPOSED):
- Court rules collected:
  - PCT specs 7-8-2024: native PDF or PDF/A, no active elements, CAdES/PAdES, 52 MB per document;
  - PAT: PAdES only;
  - PTT/SIGIT: PDF/A-1a/1b only, 50 MB per file from 4-6-2026, names ≤100 chars.
  - PDF/A-1b is the profile all three accept.
- Validator table:
  - veraPDF for PDF/A;
  - Open XML SDK (Office 2019, Transitional) for DOCX/XLSX;
  - ODF Validator plus a LibreOffice round-trip for ODF 1.3.
- Reading phases: R0 hardening, R1 stdlib formats, R2 formats that need new dependencies.
- Writing phases, in the app from PaperDocument: W1 PDF/A-1b, W2 DOCX/ODT/RTF/TXT/MD/HTML, W3 XLSX/ODS/CSV.
- Contract: export_file(format), for apps that declare it, after evals.

Archive: rfc/007 (WhatsApp) went to archive/rfc-0006 as "ritirata".

R0a, done locally in the server worktree:
- casefile/ooxml.py:
  - _outer_paragraphs: a table cell no longer re-reads nested w:p (was quadratic);
  - read() and tables() walk iteratively: no RecursionError at depth 5000;
  - a part containing <!DOCTYPE (UTF-8 or UTF-16) is refused before parsing;
  - is_word() tells a Word file from another ZIP.
- fascicolo.py: content sniffing (PK plus word/document.xml → DOCX), and module imports instead of lazy ones.

Upload, audit point 4, with NO per-user limit:
- protocol.MAX_UPLOAD_CHARS = base64 length of MAX_FILE_BYTES, on Attachment.data and UploadRequest.data;
- app.BodyLimit refuses the attachments route at the declared length past UPLOAD_BODY_BYTES;
- decode_file runs in a thread (upload_attachment, runs._start_reading);
- capacity stays global.

Verification:
- 6 new tests in tests/test_large_case.py (5) and tests/test_fix_srv_a.py (1);
- all 6 FAIL with the HEAD versions of the 5 source files put back, and pass now;
- `python -m ruff check .`: all checks passed;
- `python -m pytest -q`: 1053 passed, 22 skipped;
- eol.py: LF everywhere (runs.py was CRLF at HEAD and stays so).

Open:
- the user's 4 decisions on rfc/051;
- R0b (readers in a child process with timeout and RLIMIT_AS);
- commit and release of everything (OK needed).
