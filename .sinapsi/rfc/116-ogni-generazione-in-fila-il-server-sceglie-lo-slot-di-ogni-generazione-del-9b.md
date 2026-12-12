# RFC 116 — Ogni generazione in fila: il server sceglie lo slot di ogni generazione del 9B

> Status: **BUILT AND MEASURED, NOT RELEASED** (12-12-2026) · Classification: **LTS REQUIRED**

## Release criterion
observable behaviour (tokens per second of each user when two or more write at once) · runtime (the API asks
llama-server `/slots` before every generation and sends `id_slot` with every request)

## Context
rfc/115 left this open: its row of slots (`Scheduler.row`) covered only the tasks of one `leggi_insieme` call. Every
other generation was left to llama-server, which picks the slot by prompt similarity, else the least recently used.
Two users at once then fell in slots by chance, and so did a run's helpers beside its steps.

Facts, each measured on the production 9B (synthetic prompts, production idle, 12-12-2026):
- **llama-server batches only slots in a row.** With `--no-kv-unified` a decode takes sequence ids that follow
  one another; any other set is decoded in several passes. One generation 61 tokens/s; two in slots 0 and 1,
  58 each; two in slots 0 and 2, 29 each; four in a row 51 each.
- **Reading a prompt costs 2 620 tokens/s**: 22 000 tokens 8.5 s, 43 000 tokens 17.6 s.
- **A prompt whose slot was given to another comes back from RAM** (`--cache-ram 8192`, on in production).
  llama-server saves a slot's state when a different prompt is placed in it, and loads it into whatever slot the
  first prompt is next asked in, placed or not: 43 000 tokens back in 0.65 s against 0.52 s in the slot that
  still held them. A state of 22 000 tokens takes 550 MiB: the cache holds about 330 000 tokens.
- **A prompt held by an idle slot goes to RAM only when the next task starts on the server**
  (`--cache-idle-slots`, on by default; `cache_idle_slots()` in the deployed source, commit 15fcfc7). Asked in
  another slot before that, it is read again from the first token.
- **A one-token request placed in a slot sends its state to RAM**: 0.33 s over 22 000 tokens.
- **While a slot reads, the others almost stop.** A batch holds 2 048 prompt tokens and one token of each slot
  that writes: beside a read of 21 000 tokens (8.4 s) a generation wrote 18 tokens, 2.1 a second, then 61 again.

So the reason rfc/115 gave for not placing every generation («it loses a long run's read prompt») holds only for a
prompt left in an idle slot while no other task starts, and one small request removes it.

## What was built
The server places every generation of the 9B (`agent/scheduler.py`, one policy for steps, queries, cards and checks).
1. **Who generates now**: the slots placed here and not yet left, and the ones `/slots` says are processing
   (another client of the model server: a bench, a probe). When `/slots` fails, only the first.
2. **The slot** (`Scheduler._place`), among the free ones, by these rules in order:
   - it leaves the generating slots in the fewest rows (one, whenever a slot beside them is free);
   - it still holds this conversation's prompt (`_wrote`: slot → the conversation that last wrote in it);
   - it does not hold the prompt of another conversation that wrote in the last `HOME_S` (300) seconds;
   - it is beside those conversations' slots, so that two users who write in turn are already neighbours;
   - it was left the longest ago.
3. **Leaving a slot that still holds the conversation's prompt** (the row is elsewhere): a one-token request is
   placed in the slot left (`Scheduler._set_aside`, `LlmClient.set_aside`), which sends the prompt to RAM, and the
   generation finds it in its new slot. Without `--cache-ram` the prompt is read again, as without that request.
4. **`Scheduler.row` is gone**: the lanes of `leggi_insieme` are conversations like any other, and rule 2 puts them
   side by side. `INTAKE_SLOT` and `INTAKE_PREFIX` keep their meaning (a slot kept for the filter; the run in the
   filter's slot); they no longer decide whether the server places.
5. **The run log names the slot of each call** (`calls[].slot`), a number beside the other numbers.
6. **A bench of users at once** (`evals/task_bench.py --users N`): N turns at a time in one process, as N accounts
   on one API; each turn keeps its own log lines and 9B calls, and its runs are found by session.

## Measure
Check on the trainer: server 1921 passed, 19 skipped; modules 392; cross checks green.

Bench, 17 synthetic turns, two at a time, each tree alone on the model server; base is e774b99 (production).
A call «slow» wrote under 45 tokens/s (40 tokens or more).

| run | tree | bench | turns, summed | 9B writes | slow calls | passed |
|---|---|---|---|---|---|---|
| 1, base first | base | 268.6 s | 513.9 s | 38.3 tok/s | 23 of 38 (9 099 of 13 043 tokens) | 17/17 |
| 1 | new | 217.9 s | 409.5 s | 48.8 tok/s | 13 of 43 (2 370 of 11 086 tokens) | 15/17 |
| 2, new first | base | 263.8 s | 504.3 s | 38.0 tok/s | 20 of 36 (7 299 of 12 446 tokens) | 16/17 |
| 2 | new | 202.1 s | 373.9 s | 52.0 tok/s | 6 of 36 (1 631 of 10 780 tokens) | 16/17 |

- With the new tree every set of generations at once was one row (the slots of each call, from the run log). The
  slow calls left each overlap a neighbour that was reading its prompt, or three others writing.
- One user (17 turns, one at a time): new 349.7 s, 57.9 tok/s, 68% of prompt tokens cached, 15/17; base 362.3 s,
  57.8 tok/s, 69%, 15/17. No regression.
- The failed cases differ at every run and in both trees: a wrong page in a citation, a summary written as
  `{"summary": …}`, a wrong total. They are the 9B's own slips, read case by case, on the same prompt.
- Rule 3 through `Scheduler` on the real server: a second step that moves beside the only generation running,
  its prompt of 13 000 tokens only in the idle slot it leaves. With the set-aside: placed after 0.24 s, 13 057 of
  13 081 tokens cached, 0.65 s. Without: none cached, 5.3 s, and the other generation lost the same 5 s.

## Alternatives
- **`--kv-unified`.** One KV for every slot removes the constraint, but every decode then attends over the cells
  of all four slots, and it is a change to the model service. Not measured; rejected for now.
- **Keep each conversation in its slot and accept the passes.** Two users whose slots are not neighbours stay at
  half speed for as long as they overlap.
- **Move only small prompts** (a token threshold, the size from `/slots`). Rule 3 makes every move cost under a
  second, so no threshold is needed.
- **Own bookkeeping only, no `/slots`.** A request placed in a slot another client is using is held by
  llama-server until that slot frees: a bench beside production would stall a user's turn.
- **Rely on `--cache-idle-slots` alone, no set-aside.** It saves an idle slot only when another task starts: a
  run's next step that moves while nothing else started reads its whole prompt again (measured above).

## Decision
Accepted and built. Two users at once write at 49-52 tokens/s instead of 38, and their turns take 20-26% less.
The release to production waits for the owner's OK.

## Consequences
- One `/slots` request before every generation (0.4 ms idle).
- The RAM cache becomes part of how a turn performs: with `--cache-ram 0` a move costs a read of the prompt.
- llama-server no longer picks a slot by similarity. What it found that way, a conversation's own prompt, rule 2
  finds by name; the prefix all runs share (2 417 tokens) is in every slot that held a run.
- A generation is placed when it starts and never moved: when the middle one of three ends, the other two are
  apart until one ends. Not seen in the bench.

## Open
- **A read stops the others** (the last fact above). No placement avoids it: it is `--batch-size 2048` of
  llama-server. A smaller batch gives the writers a token every batch at some cost for the reader; it is a change
  to the model service, to measure on its own and to make only with the owner's OK.
