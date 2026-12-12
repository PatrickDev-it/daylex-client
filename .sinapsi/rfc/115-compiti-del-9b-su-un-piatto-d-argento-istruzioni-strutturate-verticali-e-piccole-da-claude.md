# RFC 115 — Compiti del 9B su un piatto d'argento: istruzioni strutturate, verticali e piccole da Claude

> Status: **IMPLEMENTED, NOT RELEASED** (items 1, 2, 3, 5; item 4 deferred) · Classification: **LTS REQUIRED**

## Release criterion
public contract (the WORK tools' input schema, catalog.py) · observable behaviour (time and quality of a turn)

## Context
The owner's review (2026-12-10) looked at a request for a careful analysis of an attached appeal. Claude made a
three-step plan, the turn took more than 8 minutes, and it showed four «Fonti e riscontri» cards. The 9B performs
best when it is handed small tasks, specific to a lawyer's work, that spell out what to do and what not to do.

Before this RFC (`src/server/daylex_server/`):
- A WORK call was one free-text field, `compito`, with no structure for the instruction.
- The run's shape came from regexes on Claude's own words (case analysis, critique, law retrieval, playbooks), so
  the same request worded differently cost 1 call or 6.
- Every `leggi` was a whole pipeline run, and three steps made three runs one after the other.
- The 9B never saw a lawyer's method: a generic system prompt, then `RICHIESTA:` and the task.

## What was built
1. **A structured WORK call** (`agent/catalog.py`). `leggi`, `scrivi_documento` and `modifica_documento` take
   `ricetta` and `obiettivo` (required) and `materiale`, `dati`, `istruzioni`, `vincoli`, `forma`, `norme`
   (optional, each bounded). The free `compito` is gone from the three tools. Claude never writes the 9B's prompt.
2. **Vertical recipes** (`agent/recipes.py`, one table): 12 for reading (domanda, riassunto, analisi_atto,
   analisi_provvedimento, analisi_contratto, verifica, estrazione, confronto, cronologia, quesito, revisione,
   strategia), 19 for writing (diffida, parere, comparsa, …), 3 for editing. Each holds the method, the mistakes to
   avoid, the form and the checks before handing over.
3. **One skeleton, in code** (`Brief.render`): COMPITO/OBIETTIVO, MATERIALE, DATI DELL'AVVOCATO, COME PROCEDI,
   IN PARTICOLARE, REGOLE DI QUESTO COMPITO, ERRORI DA EVITARE, FORMA, PRIMA DI CONSEGNARE CONTROLLA. The same
   call gives the same prompt; a section with nothing to say is left out. Not Jinja: plain code, tested once.
4. **The recipe decides the phases.** Its flags (`norms`, `playbooks`, `analysis`, `critique`) and Claude's `norme`
   start verified law, the drafting guides, the case analysis and the critique. No regex reads the task for that.
5. **Lean planning** (Claude's prompt in `catalog.py`): one precise question is one `leggi` with `domanda`; an
   analysis is one `leggi` with its recipe; a document is written straight from the attachments, with no reading
   step first.
6. **The bench** (`evals/task_bench.py`): 13 synthetic turns (questions, summary, analyses, extraction, a term to
   verify, a diffida, a parere, a correction, a comparison, a chronology, a point of law, a greeting), run with the
   real Claude and the real 9B on the trainer, HEAD (`base`) against the working tree (`cand`).

**Deferred: item 4 of the proposal** (independent tasks in parallel on the 9B's free slots). It is the lever left
for time.

## Measure
Passed cases of 13 / seconds / tasks to the 9B / 9B steps. The candidate changed between runs (each run found
defects, fixed before the next); `base` is always HEAD. full12 is the final tree (e59ad13a86b9).

| Run | cand | base |
|---|---|---|
| full1 | 10 / 466.6 / 14 / 38 | 9 / 713.9 / 19 / 40 |
| full2 | 9 / 471.3 / 16 / 32 | 10 / 657.2 / 15 / 28 |
| full3 | 12 / 380.5 / 13 / 22 | 9 / 466.0 / 15 / 26 |
| full4 | 11 / 681.1 / 15 / 29 | 9 / 809.4 / 16 / 36 |
| full5 | 10 / 452.6 / 13 / 26 | 7 / 771.4 / 19 / 39 |
| full6 | 11 / 483.2 / 15 / 28 | 10 / 642.5 / 17 / 29 |
| full7 | 12 / 437.4 / 13 / 23 | 7 / 1052.6 / 20 / 57 |
| full8 | 11 / 364.5 / 14 / 19 | 10 / 687.9 / 16 / 29 |
| full9 | 11 / 681.0 / 14 / 53 | 11 / 564.9 / 16 / 31 |
| full10 | 13 / 531.6 / 13 / 25 | 9 / 583.5 / 15 / 27 |
| full11 | 13 / 468.0 / 13 / 26 | 10 / 567.3 / 14 / 25 |
| full12 | 13 / 484.4 / 12 / 22 | 9 / 678.4 / 17 / 38 |

- **Quality went up.** Mean passed: 11.3 against 9.2; the last three runs are 13/13 against 9-10/13. From full11
  the bench also asks that a writing case leaves a document: in full9 and full10 `base` passed the parere while
  only listing the contract's data.
- **Blind judge on full12** (a fresh agent, answers shuffled per case, key opened after): candidate preferred in
  9 cases, base in 2 (cronologia, quesito), 2 ties. Mean scores 1-5, cand against base: correctness 3.9 / 3.5,
  completeness 4.4 / 3.8, to the point 4.0 / 2.8.
- **Time fell by 28%, not 40%.** Mean of 12 runs: 491.9 s against 682.9 s. The last three: 494.7 s against
  609.7 s (−19%). The bar of the proposal («at least 40%») is **not met**. The candidate is faster on every
  reading case; it spends its time writing (a parere of 115 s where `base` wrote none) and on the point of law,
  which `base` lets Claude answer alone with no verified norm.

## What the bench found, and fixed in the product
Each has a test that names the case.
- **Counts the server gives, because a refusal cannot make the 9B count right.** The days block writes the day a
  term ends, with the holiday that moves it and the ferial variant (`legal/terms.py`); any task naming days gets
  the block; a term the request *gives* («con un termine di 15 giorni») is not measured on the case's dates.
- **Shown arithmetic is accepted** (`casefile/provenance.py`): a total of listed amounts, a shown product, a shown
  deadline, a change between two amounts of the case.
- **A refusal says which words and what to do**: the quote that is not on the page; the addends of a total the
  text lists; the sum the listed amounts come to when the total is miscounted; what to do with a figure that is in
  no source.
- **Loops closed**: a page written back as it stands is a no-op (it had been accepted 17 times).
- **`valori`**: the extraction asks for strings and copies the answer's words (a nullable field invited «null»);
  a refused name is told why; only the server's own numbered names are reserved.

## Open
- **Time**: item 4 (parallel tasks), and the length of what the 9B writes: a «parere breve» came out long.
- **Terms counted backwards** («settanta giorni prima dell'udienza») are not in the days block; months
  («36 mesi dal 01/01/2025») are not counted either: the judge found 31/12/2026 for 31/12/2027.
- **A duration that is not on the cited page passes provenance**: only amounts and dates are compared.
- **Law retrieval for a diffida** brings norms the letter does not need (art. 1454 c.c. for a plain recovery).
- **The 9B's slips the checks do not see**: a row out of order in a chronology, the date of the filing taken
  for the date of the decree, a role mislabelled in a long analysis.

## Alternatives
- **Only a longer system prompt for the 9B.** It does not split the work, and Claude's per-task knowledge is lost.
- **Let Claude write the 9B's whole prompt.** That makes it unbounded and impossible to test, and it moves the
  harness's rules into the planner.
- **Jinja templates.** One skeleton with optional sections needs no template language; code keeps it typed and
  tested with the recipes.

## Decision
Built and green on the trainer (tree e59ad13a86b9: 1899 passed, modules 392). Quality is above today's; the time
bar is not met. Release is the owner's call, with that number in hand. Next: item 4, then the open points above.

## Consequences
- The tool schema changed, and with it Claude's prompt: an app build is not needed, the contract is server-side.
- A phase now runs only when the recipe or `norme` asks for it. The bench is the guard: run it before a release
  (`evals/task_bench.py` on the trainer, real Claude and 9B).
