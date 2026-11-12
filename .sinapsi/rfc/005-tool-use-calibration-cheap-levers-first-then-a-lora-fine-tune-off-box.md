# RFC 005 — Tool-use calibration: cheap levers first, then a LoRA fine-tune off-box

> Status: **PROPOSED** (plan only, nothing built) · Classification: **RESEARCH**

## Release criterion
Observable behaviour on held-out eval scenarios (never trained on): gate refusals per run at most half of today's,
every eval check at least today's level (fascicolo 63/63, long_precedent 22/22, model bench >= 0.931), decode
speed within 5 % and VRAM margin >= 8 % at 8 slots. A trained adapter also needs the user's go-ahead: loading it
restarts paperagent-llm, which wakes the trainer's GPU job (see Consequences).

## Context
Real use, 2026-10-13 → 2026-10-27, from the production run log (eval/smoke sessions excluded; counts only, the
log holds no text by design): 161 runs in 72 sessions, median 4 steps, p90 10.
- 78 runs (48 %) met at least one gate refusal: search_limit 150, facts 36, unchanged 22, arguments 15,
  copied_block 2, duplicate/repeat/sources 1 each. cerca_fonti was called 168 times.
- search_limit is ~0.93 wasted calls per run, but one kind covers four causes in `gates._consulted`: closed
  (rfc/003 part A closes on purpose), allowance reached, the same search again, no room in the slot. The log
  cannot tell them apart, so the share a model change could fix is unknown.
- The model learns the allowance only by being refused: no tool result says how many consultations remain.
- Hardware: one RTX 5060 Ti, 16 GB, shared with user `trainer`; llama-server peaks at ~14.3 GB. A QLoRA pass
  on the 27B base (4-bit weights ~14 GB plus activations at 8-16k context) does not fit there even alone.

## Proposal
Step 0 — measure (one small patch, no model change):
- the run log records the search_limit cause, as `claims` already does for the reply check (sorted names);
- each server-tool result header carries the consultations left (`rimaste`). It sits in the tool result, after
  the cached prefix, so SYSTEM_PROMPT and the tool list stay static. Stage it, compare with fascicolo_e2e and
  long_precedent_e2e, deploy if refusals fall with every check held.
Step 1 — decide on two weeks of real runs after step 0. If refusals per run are still above half of today's,
go to step 2; otherwise close this RFC.
Step 2 — data, without beta testers' case files: the eval harness on synthetic case files (fascicolo,
long_precedent, precedent scenarios plus new synthetic variations) run against staging at temperature 0.7,
N=4 trajectories per prompt, full transcripts kept on the client side only, in the stage dir. Each trajectory is
scored by the existing checks (facts, memo checks, refusals, steps). Keep the best of N where every check passes
(rejection sampling, SFT), and pair best against worst on the same prompt for DPO. Hold out 20 % of scenarios.
Step 3 — train off-box: rented 48-80 GB GPU for a few hours, bf16 Qwen3.8-27B base, LoRA r=16 on attention
and MLP, the model's own jinja chat template (the one llama-server renders with --jinja) so tool-call syntax does
not drift. Convert with llama.cpp `convert_lora_to_gguf.py`; load with `--lora` on the unchanged IQ3_XXS base
(no requantisation, model sha unchanged; rollback is removing the flag).
Step 4 — accept against the release criterion on the held-out scenarios and the 10-task model bench.

## Alternatives
- Train on the production GPU: does not fit next to llama-server, and evicting the trainer is not ours to do.
- Merge the adapter and requantise with an imatrix: a new model sha, a full rebench and a lang_bias rebuild; only
  if `--lora` costs more than 5 % decode or more VRAM than the margin allows.
- Tighter gates only: they already refuse; they cannot make the model plan its consultations.
- Drop cerca_fonti from the tool list once the allowance is used: breaks the static, cached prefix (rfc/003).

## Decision
Pending. Step 0 is a normal patch under the deploy authorization; steps 2-4 need the user's go-ahead (rented GPU,
llama-server restart).

## Consequences
- Generating data uses production GPU slots: run it when activeRuns is 0, as the evals are.
- An adapter adds memory to each slot's compute; VRAM margin is 10 % today, so measure before release.
- Restarting paperagent-llm SIGCONTs the trainer: an agreed window with the user, never autonomous.
- The adapter is tied to this base sha: a model migration means retraining or dropping it.
