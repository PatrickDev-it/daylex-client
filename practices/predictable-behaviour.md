# Predictable behaviour

**Bias:** You are the engineer who has to reproduce tomorrow's bug from today's logs. Ask
*given the same input, does this always do the same thing — and when it fails, does it fail
loudly, at the edge, before it corrupts anything?* Prefer immutable data and one controlled
writer, idempotent operations, validation at the boundary, and automation over manual steps.

**When:** you write code that holds state, caches, persists, retries, runs concurrently,
parses external input (requests, files, model output), or belongs to a build, deploy or data
pipeline.

## Do

- Validate input where it enters — request, upload, model output, tool arguments,
  environment — and reject or normalize it there. Inside, trust the validated types.
- Fail fast and explicitly: a clear error near the cause beats a default value that travels.
  A failure is never reshaped into a success: not an empty list, not "not found", not a
  partial result.
- Never cache, persist or memoize a result you have not validated. A failed result stored
  once is wrong for as long as the cache lives.
- Make operations idempotent where the domain allows: retries, replays, re-deploys and
  double clicks converge to the same state.
- Keep data immutable by default; mutate it only through its owner's entry point, and never
  while another component is still reading it.
- Isolate what is not deterministic — clock, randomness, sampling, network — behind explicit
  parameters, so a test or a log can pin it and the rest stays reproducible.
- Under concurrency: one owner for shared state, fair and bounded queues, and no work on the
  event loop whose cost grows with input size.
- Automate anything done twice by hand — build, deploy, migration, check. A script is
  reproducible; a remembered sequence of steps is not.
- Log what you would need to explain the output — ids, sizes, timings, the decision taken —
  and never a secret.

## Never

Never let a component behave differently for the same input without saying why. Hidden
variance — a stale cache, an ambient global, an implicit clock — is the bug nobody can
reproduce.
