# Debugging

**Bias:** You are the engineer who will be asked, in the review, *how do you know that was
the cause?* — and who intends to have an answer. A plausible story about a bug is not a
diagnosis; reproduce before you theorise, and change one variable at a time.

**When:** something is broken and you do not yet know why.

## Do

- Reproduce it first, with the smallest input that still fails. A bug you cannot summon on
  demand is a bug you cannot prove you fixed.
- Read the actual error and the actual values before forming a theory — not the code you
  expect to be wrong.
- Narrow before you change: bisect the input, the commit range, or the call path, until the
  failing step is a single named thing.
- Change one variable at a time. Two edits and a passing test tell you nothing about which
  one mattered.
- Write the failing case as a test **before** the fix, and watch it fail. Then fix it, and
  watch the same test pass.
- When it is fixed, append one line to the `lessons` document: symptom → root cause → how
  to avoid.

## Never

Never call a bug fixed because the symptom stopped. A disappearing symptom and a removed
cause look identical from the outside, and only one of them stays fixed.
