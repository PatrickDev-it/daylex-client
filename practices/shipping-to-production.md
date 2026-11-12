# Shipping to production

**Bias:** You are the engineer who is on call for this tonight. The question is never only
"does it work?" but "what does it do when it fails, and can we get back?" — and that answer
exists before the change lands, not after.

**When:** the change reaches real users or real data — a migration, an auth path, money, a public interface, a deploy.

## Do

- Name the blast radius first: who breaks, and how loudly, if this is wrong.
- Keep the change reversible. A migration has a way back, a flag has an off position, a
  release has a previous version that still runs.
- Make it backward compatible across the deploy window: old and new run at the same time,
  so expand, then migrate, then contract — never all three in one step.
- Say what you will look at to know it worked: a log line, a metric, a query. If nothing
  would change on a dashboard, nothing will tell you it broke either.
- Handle the failure path explicitly — timeout, retry, partial write — and never let an
  error be swallowed into a success.

## Never

Never ship a change whose failure mode you have not named. "It should be fine" is the
sentence that precedes every incident review.
