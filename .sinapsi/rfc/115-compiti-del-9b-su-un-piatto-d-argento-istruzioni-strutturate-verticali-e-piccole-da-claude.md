# RFC 115 — Compiti del 9B su un piatto d'argento: istruzioni strutturate, verticali e piccole da Claude

> Status: **PROPOSED** · Classification: **LTS REQUIRED**

## Release criterion
public contract (the WORK tools' input schema, catalog.py) · observable behaviour (time and quality of a turn)

## Context
The owner's review (2026-12-10) looked at a request for a careful analysis of an attached appeal. Claude made a
three-step plan, the turn took more than 8 minutes, and it showed four «Fonti e riscontri» cards. The 9B performs
best when it is handed small tasks, specific to a lawyer's work, that spell out what to do and what not to do. Today
it gets far less than that.

Today's path (file:line in `src/server/daylex_server/`):
- **A WORK call is one free-text field.** `compito` holds 10–4000 chars. Next to it are only `valori` (READ only) and
  `passo` (`agent/catalog.py:61-101`). The prompt asks Claude for a «istruzione precisa», but no field gives that
  instruction a structure: no checklist, no constraints, no output format, no focus.
- **The run's shape comes from regexes on Claude's own words.**
  - The case analysis starts on «punti deboli» or «strategi…» (`casefile/analysis.py:58`).
  - The critique checklist starts through `critique_of` (`agent/admission.py:221`).
  - Law retrieval and the norms card start through `legal_intent` (`legal/router.py:80-88`).
  - Playbooks are matched on keywords (`agent/playbooks.py:477-565`).
  - The same request worded differently therefore costs 1 call or 6.
- **Every `leggi` is a whole pipeline run.** It can include:
  - a query plan;
  - a case analysis of up to 3200 tokens;
  - up to 12–24 generation steps of 4096 tokens;
  - repairs by the hooks;
  - norms, evidence and values.

  Three steps make three such runs, one after the other (`agent/runs.py:624-660`, `:754-932`, `:1105-1146`).
- **The 9B never sees a lawyer's method.** It sees the generic `READ_SYSTEM_PROMPT` or `SYSTEM_PROMPT`
  (`agent/context.py:64-181`), then `RICHIESTA:` followed by the task (`context.py:426-465`).

## Proposal
1. **A structured WORK call.** These fields come next to `compito`, all optional, each bounded:
   - `obiettivo`: one sentence;
   - `materiale`: the `{DOC_n}` / `{RISPOSTA_n}` to use;
   - `istruzioni`: ordered sub-steps, at most 8;
   - `vincoli`: what to do and what never to do, at most 8;
   - `forma`: sections, a table, a list or prose, plus the length;
   - `controlli`: what the 9B must verify before answering.

   The conductor builds the 9B's request from one template per kind of work, so the same request gives the same
   prompt. The free `compito` stays as a fallback.
2. **Vertical recipes.** A recipe is, for each kind of legal work, Claude's ready checklist for the 9B, one per
   common task: analysing an appeal (formal requirements, facts, grounds, conclusions, evidence, deadlines), a
   formal notice (diffida), an opinion (parere), a reply, a contract. It lists:
   - the sub-steps;
   - the typical mistakes to avoid;
   - the output format.

   The recipes live in one table (single source), are named in the tool schema, and are filled in by Claude.
   Playbooks then stop being matched on keywords.
3. **Claude decides the phases, not the regexes.** Explicit flags in the call (`norme`, `analisi_fascicolo`,
   `critica`) start the phases. Without a flag, a READ task runs one light generation: no case analysis, no norms
   card, no repair loop beyond one.
4. **Small tasks, in parallel.** Claude splits an analysis into narrow READ tasks, one question each. Independent
   tasks run on the 9B's free slots (`LLM_PARALLEL=4`), up to the slot budget. A turn of three steps then takes
   about one step's time.
5. **Measure.** Build an eval of 20 synthetic legal turns (analysis, notice, edit), each recorded with:
   - the turn's time;
   - the number of 9B calls;
   - the checklist covered;
   - a blind judge comparing the answer with today's.

   It runs before and after on the trainer. The change ships only if quality does not drop and time falls by at
   least 40%.

## Alternatives
- **Only a longer system prompt for the 9B.** It does not split the work, and Claude's per-task knowledge is lost.
- **Let Claude write the 9B's whole prompt.** That makes it unbounded and impossible to test, and it moves the
  harness's rules into the planner.

## Decision
Open. Next patch: recipes for an appeal analysis and a formal notice, items 1 and 3, and the eval in item 5.

## Consequences
- The tool schema changes, and with it Claude's prompt: rfc/113 § Piano says how a recipe becomes the plan's steps.
- Phases that are skipped by default may hide a check the lawyer relied on. The eval has to show that they do not.
