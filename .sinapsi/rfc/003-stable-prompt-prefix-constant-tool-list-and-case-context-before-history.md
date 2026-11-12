# RFC 003 — Stable prompt prefix: constant tool list and case context before history

> Status: **A ACCEPTED and deployed (22f230e7c24b, 2026-10-27) · B DECLINED** · Classification: **LTS REQUIRED**

## Release criterion
Runtime: on the same eval (fascicolo_e2e, long_precedent_e2e), the share of prompt tokens served from the slot
cache goes up and prefill time goes down, with no lost facts and no new refusals. Measured on a staging API
beside production (same llama-server), then deployed.

## Context
llama-server (8 slots, `--cache-ram 0`, no `--cache-reuse`) reuses only the longest common token prefix of a
slot. Prefill runs at ~830 tok/s. The Qwen template renders the tool schemas inside the system block, BEFORE
every message. Measured on production 0f22ab6e323e (llama journal, runs.jsonl):
- **Within a run**: `scheduler.generate` sent `WRITING_TOOLS` instead of `LLM_TOOLS` once `can_consult()` turned
  false (V4). The prefix broke right after the system prompt: one step re-read 10,109 tokens in 11.7 s
  (f_keep 0.28). Multi-step runs re-read 15-23k tokens, 18-28 s of prefill each.
- **Across turns**: the first step of each turn reuses only system + tools (cachedTokens 5,309, f_keep ~0.48).
  The history sits before the one user message that carries OGGI, the document and the case file, and keeps
  only the raw prompts: everything after the tools is re-read, ~5-6k tokens, ~6-7 s per turn.

## Proposal
**A — the tools never change within a run** ("mask, don't remove"). `generate` always sends `LLM_TOOLS`.
Closing the consultations is said, not done by shrinking the list:
- no answer fits beside the request at step 1 → `CONSULT_CLOSED_NOTE` goes into the request (not yet read);
- the room fills mid-run, or two SEARCH_LIMIT refusals → the note is APPENDED after the tool results;
- `gates._consulted` refuses any consultation once `consult_closed` (the safety net the list used to be).
Every step then extends the previous one; only appended tokens are prefilled.

**B — stable case context before the history** (separate patch, measured on its own). The first user message
carries what changes least: OGGI, the FASCICOLO cards (and full text when it fits), then the document; the
history follows; the last message carries the prompt-dependent parts.

## Alternatives
- `--cache-reuse` (KV shifting): approximate, changes the model's attention on shifted chunks; not measured,
  and does not fix the tool block, which sits before everything.
- Storing the full past user messages server-side: append-only, but the case file would repeat every turn
  and fill the slot.
- Keeping `WRITING_TOOLS` and re-warming: the re-read IS the cost.

## Decision
A deployed. B declined: the FASCICOLO block changes from turn to turn (new uploads, prompt-chosen passages,
full text switching on/off — measured with the e2e conversation), so the stable prefix it would add is at most
~1 s of prefill per turn, against moving every per-turn part to another message.

## Results (staging 941bfdbedc73 beside production 0f22ab6e323e, same llama-server, 2026-10-27)
| eval | production | A |
|---|---|---|
| fascicolo_e2e (3 conv × 4 turns) | 63/63, wall 967 s, cached 0.591, prefill 230.8 s | 63/63, wall 739 s, cached 0.611, prefill 242.6 s |
| long_precedent_e2e (2 memos) | 22/22, 1,602 s, prefill 170.9 s, outcomes stuck + partial | 22/22, 1,270 s (−21 %), prefill 127.0 s (−26 %), done + partial |

Fascicolo turns rarely close consultations: A is neutral there. On the long memo the prefix holds across the
closing step. Two runs per side: the direction, not the size, is the finding.

## Consequences
- The model may still call a closed consultation: one refused step, capped by MAX_CONSULT_REFUSED. Seen on
  staging: 3 `search_limit` refusals in one memo run (10 steps), which still ended faster. Watch
  `refused.search_limit` in runs.jsonl.
- Structured calls (`tools=[]`) keep a different prefix: their slot cost is point 3 (post-reply checks).
- Tests: `test_the_steps_of_a_run_extend_one_another` asserts every step's messages extend the previous ones
  and the tool list is constant; it fails on the old code.
