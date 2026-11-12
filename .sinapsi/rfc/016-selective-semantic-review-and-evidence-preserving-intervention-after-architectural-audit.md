# RFC 016 — Selective semantic review and evidence-preserving intervention

Status: PROPOSED · Audit and offline probes only; no production activation authorized by this document.

## Problem and reproduced evidence
The user requests a decision on the experimental semantic judge without sacrificing useful legal reasoning.
An inventory parses 54 Python runtime files and reads 110 Dart files: 164 files, 39,087 lines.
This is static coverage, not a claim that every line has an independently proven semantic specification.
Sinapsi gives exact symbols but STRUCTURE is absent; actual callers were checked in source/AST.

Executable probes reproduce an invalid page rejected before the shared review budget, admitted after exhaustion.
The same invalid chat reference triggers one follow-up, then the same hook is skipped.
The shadow sampler excludes ordinary factual clauses, cuts complete sentences at 350 characters,
ignores later consultations, and samples obsolete write-call text rather than the current document.
An invalid support quote is counted alongside an entailed verdict in observational metrics.
Structured analysis preserves an unsupported conditional conclusion and unchecked strategy figures/parties.
These are synthetic counterexamples to coverage/enforcement, not estimates of production error frequency.

## Proposed decision
Do not turn the current whole-sentence shadow judge into a general blocking gate.
First separate finite correction attempts from mandatory validation at publication/commit.
Exact nonexistent references and demonstrable contradictions do not become valid after a retry budget is spent.
Do not equate unavailable legal snapshot data with proof that a norm does not exist.

Use the actual candidate document after successful edits, plus final chat and structured legal cards.
Bind each candidate claim/span to content revision, source IDs, page, quote offsets and evidence role.
Keep source utterance, allegation, judicial holding, uncertain OCR, law and the writer's inference distinct.
A previous AI draft can support 'the draft says', not become independent proof of its own premises.
Recover the cited page and neighboring conditions before judging; no decisive sentence truncation.
If a whole dependency unit cannot fit, abstain and record coverage rather than judging a misleading prefix.

Extend the existing support/outline source-attribution mechanism instead of adding an unrelated judge stack.
A bounded semantic reader should identify only unsupported promotions of role, condition, cause, certainty or quantity.
A correction needs a valid source-bound literal witness and stable claim identity; a quote alone is not entailment.
Preserve declared hypotheses, defense arguments, alternative legal readings and requests for further evidence.
Return a local issue/qualification request, never an unrestricted model-generated rewrite of the answer.
Expose only useful natural-language conclusions; keep proof metadata in diagnostics.

## Experiment registered before results
Compare the current semantic-audit prompt with a source-bound selective prompt on 20 fixed synthetic cases.
Use two source/claim orders and two repetitions, interleaving prompts on the same deployed Qwen model.
This is a direct-model prompt/schema comparison with complete short sources, not an agent or latency experiment.
Also evaluate a conservative existing-prompt policy: intervene only on contradicted plus a nonempty literal quote.
This third policy is declared before inspecting the pending experiment output and needs no additional generation.
Report unsupported intervention, missed documented errors, hypothesis interference, order sensitivity and cost.
Judge agreement and intervention quality are separate metrics; repetitions are not independent cases.
No result on these self-authored cases permits production semantic gating without an external holdout.

## Acceptance and alternatives
A release requires independent legal adjudication, realistic anonymized cases, a stable uncertainty policy,
repeated counterbalanced end-to-end comparison and measured factual benefit without increased harmful edits/refusals.
Use risk/coverage and precision-recall curves, not one overall accuracy or confidence supplied by the judge.
Keep off/shadow and rollback available; compare local qualification with general blocking and no semantic intervention.
Reject full-answer rewriting, unrestricted context stuffing, blanket UNKNOWN refusal and repeated same-model voting as proof.
A smaller multilingual NLI model is an optional measured candidate, not an assumed upgrade from English benchmarks.
The immediate high-confidence work is coverage, provenance and commit policy; semantic automation follows its evidence.

## Offline results and revised recommendation
The fixed 20-case comparison completed 160 model calls, two prompts x two orders x two repetitions.
Current prompt: 80/80 synthetic label agreement; naive non-entailed intervention gives 32 warranted and 20 unwarranted reviews.
The preregistered conservative policy (contradicted + valid literal witness) gives 32 warranted, zero unwarranted reviews.
The elaborate selective prompt/schema gives only 3/32 warranted reviews after witness/label guards, zero unwarranted reviews.
It returns insufficient 71/80 and conflict 9/80; joint verdict/action varies in 7/20 cases.
This falsifies this particular selective prompt/schema as an upgrade; do not deploy it or infer a universal model incapacity.
Current/conservative direct-call p50/p95: 4.1115/5.438 seconds; selective: 5.858/7.557 seconds, concurrency four.
These are 20 self-authored synthetic cases, eight requiring intervention and twelve not; repeats are not independent cases.
Conservative no-intervention for insufficient/conflict is not a claim of truth or permission to suppress document conflicts.
Prefer testing the existing simple prompt with deterministic conservative policy after coverage/publication fixes.
No full rewrite or gate activation; preserve explicit hypotheses and report missing evidence through existing useful UX.
The 65-case deterministic baseline still marks 31/38 non-entailed cases traceable, with zero false blocks.
TRACEABLE concerns provenance; it is not a semantic truth assertion. No production error rate follows from this test.
Runtime stays 89d4b6566dbb, semantic mode off; production verification passes all ten checks.
Artifacts: docs/AUDIT-SEMANTICO-2026-11-02.txt; evals/out/semantic-architecture-audit.json,
semantic-current-baseline.json, semantic-selective-probe.json and semantic-three-policies.json.
Status remains PROPOSED. Independent legal holdout and end-to-end measurements are outstanding.
