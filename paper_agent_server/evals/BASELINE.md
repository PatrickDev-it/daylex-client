# Eval baseline

The reference before refactoring the large modules (`runs.py`, `agent_controller`, `WorkspaceNotifier`). After a change, run the same commands. A lower score is a regression unless the difference falls within the variance noted below.

## 2026-10-06

**Provenance** (from `/health`, printed by each eval):
- server 0.1.0, code `7ea28116939a`;
- qwen3-14b (Q4_K_M), llama build `b1-7fe450e`;
- 8 slots × 16384 tokens;
- protocol 1, language bias 50212 tokens.

The logs are on the server in `evals/out/baseline-20261006/`, and each eval's report is in `evals/out/<ts>/`.

After the baseline, the code moved to `2648fce6d94d`. That change only adds logging to the journal, so these numbers still apply.

| Eval | Command | Result | Wall |
|---|---|---|---|
| Studio scenarios | `python -m evals.run_evals --repeat 2` | 47/48 perfect scenarios · 386/388 checks | 543 s |
| Case file (fascicolo) | `python -m evals.fascicolo_e2e --parallel 4` | 80/84 facts found | 518 s |
| Case analysis | `python -m evals.analysis_e2e --repeat 2` | 42/42 checks | 117 s |
| Precedents | `python -m evals.precedent_e2e --repeat 2` | 41/48 checks | 477 s |
| Stress | `python -m evals.stress` (4 copies, concurrency 12) | 7/12 perfect runs · 106/116 checks · first feedback median 1.6 s | 588 s |

All commands run on the server from `/opt/paperagent/src/paper_agent_server` with `sudo /opt/paperagent/api/venv/bin/python`. The evals take the port and token from `/etc/paperagent`. Each one exits 0 only if every check passes.

**Known failures and variance**
- `run_evals`: `diffida_acconto` failed in one of its two repeats (the amount and date were lost after 4 edits). The other repeat passed 8/8.
- `fascicolo_e2e`: every miss is in turn 4, where the agent writes the atto: the "149[05]" figure in 2 of 4 runs and one date in 2 runs. Earlier runs scored between 80 and 83 out of 84.
- `precedent_e2e`: the weakest area.
  - In `critique`, the revision drops parts of the atto: the annulment request, the place and signature, and "(doc. 1)".
  - The final verification still finds problems.
  - In `memo`, the judgment's pages are not cited.
- `stress`: the art. 645 and L. 28/2010 references are missing in 3 runs, and 2 runs exceed the tool-error limit. On 2026-09-25 it scored about 110/116.

## After step 3 (shared modules), 2026-10-06, code `80fae5b66e77`

Same commands, same model and llama build. Logs on the server: `evals/out/step3-20261006/`.

| Eval | Baseline | Step 3 |
|---|---|---|
| Studio scenarios | 47/48 · 386/388 | 47/48 · 387/388 |
| Case file (fascicolo) | 80/84 | 80/84 |
| Case analysis | 42/42 | 42/42 |
| Precedents | 41/48 | 42/48 |
| Stress | 7/12 · 106/116 · median 1.6 s | 6/12 · 108/116 · median 1.7 s |

No regression beyond the known variance:
- `run_evals`: the one failure moved to `diffida_nuova_fattura` (1 check in 1 repeat).
- `fascicolo_e2e`: "149[05]" was missed in 3 of 4 runs, and "tempestiv" in turn 3 of one run.
- `stress`: art. 645 is now present in every `parere_opposizione_complesso` run (the guide's anchors come from the topic registry), and there are no tool-error failures. "23/2015" was missing in 2 `memo_inglese_con_web` runs and "194/2018" in 1 `nota` run.

## After step 4 (decomposition), 2026-10-06, code `bda1bbfcf0b4`

Same commands, same model and llama build. Logs on the server: `evals/out/step4-20261006/`. A recheck of the scenarios that failed is in `recheck/` (`run_evals --only relazione_costi,fuori_ambito,relazione_nuova_udienza --repeat 4` and `precedent_e2e --repeat 3`).

| Eval | Baseline | Step 3 | Step 4 |
|---|---|---|---|
| Studio scenarios | 47/48 · 386/388 | 47/48 · 387/388 | 45/48 · 384/388 |
| Case file (fascicolo) | 80/84 | 80/84 | 82/84 |
| Case analysis | 42/42 | 42/42 | 42/42 |
| Precedents | 41/48 | 42/48 | 39/48; recheck 60/72 (≈40/48) |
| Stress | 7/12 · 106/116 · median 1.6 s | 6/12 · 108/116 · median 1.7 s | 8/12 · 106/116 · median 0.1 s |

The replay harness runs a scripted fake model through the old and the new `RunManager`. It gave identical events, model requests and structured requests for every scenario involved:
- `udienza`;
- `stress_parere`, `stress_parere_costi`, `stress_nota`, `stress_memo`;
- `critique`;
- `precedent_critique`, which is the critique turn of `precedent_e2e` with its judgment, wrong memo and critique. Its checklist, verification, matrix and support check are all exercised. The outputs are `pc2_old.json` and `pc2_new.json` in the logs folder.

The failures are therefore read as model variance.

**`run_evals`**
- `fuori_ambito`: the model wrote the recipe.
- `relazione_costi`: one content check failed.
- Both pass 4/4 in the recheck.
- `relazione_nuova_udienza`: the model tries `add_table` instead of editing the existing table. It did this in 1 of 2 runs here and in 3 of 4 in the recheck. Earlier logs show the same attempt before step 4: `20260925-203551` (2/3), `20261005-120235` (1/1) and `20261005-120652` (1/3).

**`stress`**
- `parere_opposizione_complesso` failed in all 4 copies, with "645" missing in 3 of them. The baseline also missed it in 3 of 4.
- The request does contain art. 645, art. 641, L. 28/2010, art. 1495 and D.Lgs. 231/2002.

**`precedent_e2e`**
- The critique turn scored 7, 7, 8, 7 and 7 out of 11 in 5 runs. Earlier runs scored 7 and 10 (baseline) and 9 and 9 (step 3).
- The failing checks are the known ones: annulment request, place and signature, "(doc. 1)", and the final verification.
- Two parts of the new code were compared line by line with the old `runs.py` and found equivalent:
  - the gates: the order private → precedent → duplicates → reviews, the budgets, and REDO;
  - the post-reply hooks: the order, the "once per run" rule, the critique retry, and the re-verification when the calls changed.
- Watch this in the next runs. If it stays at 7–8, look at the model's output, not at the run code.

**First feedback.** The first-feedback median fell from about 1.6 s to 0.1 s; the 4 `parere` copies are at 0.5 s, against 1.7 s at step 3. The likely cause is that the SQLite reads of the case file and the library now run off the event loop (`asyncio.to_thread`), so a run no longer waits for another run's reads before its first status.

## P0 (attribution, feedback, meaning checks, reading), 2026-10-08

Same model and llama build. Each intervention was installed alone with `/tmp/p0_step.sh <step> <sha>` (it checks that `/health` reports the expected code) and measured with `thyssen_precedent --repeat 5`, `long_precedent_e2e --repeat 3` and `precedent_e2e --repeat 2`. Logs on the server: `evals/out/p0-<step>-20261008/` and `evals/out/thyssen-*`.

Thyssen "rubric" is the published score (out of 6), where the LLM judge's verdict counts. "Proxy" is the deterministic `proxies()` score (out of 5, without G5). The judge is unreliable: it marked as "errato" a correct «la Corte riferisce che la Corte torinese ipotizza…» (G2), and it gave G4 "errato" on sentences that do not talk about the isolated cautela. So read the proxy first.

| Step | Code | Thyssen checks | Rubric | Proxy | long_precedent | precedent |
|---|---|---|---|---|---|---|
| baseline | `bda1bbfcf0b4` | 49/60 | 2.80 | 1.70 | 29/33 | 37/48 |
| I1 attribution | `895a6a582395` | 52/60 | 1.60 | 1.40 | 26/33 | 45/48 |
| I1b party's ground | `c4aba86515bf` | 54/60 | 0.90 | 0.70 | 33/33 | 41/48 |
| I1c note order | `bbdcbdd28374` | 54/60 | 2.40 | 1.90 | 29/33 | 39/48 |
| I2c feedback | `f643d0403da1` | 54/60 | 1.70 | 1.30 | 26/33 | 41/48 |
| I2d quoted passage | `40da2560ce35` | 55/60 | 1.80 | 1.80 | 30/33 | 38/48 |
| I3d meaning checks | `32c1ec8aaead` | 55/60 | 1.90 | 1.70 | 30/33 | 45/48 |
| I4d reading | `ea14dcbd81f1` | 59/60 | 2.10 | 1.80 | 28/33 | 44/48 |
| I4e quote with a slip | `5fb216a74542` | 59/60 | 1.80 | 1.50 | 31/33 | 43/48 |

**Second sample.** Two batches per code; for Thyssen this gives n=10.

| | base `bda1bbfcf0b4` | I4d `ea14dcbd81f1` | I4e `5fb216a74542` |
|---|---|---|---|
| Thyssen checks | 101/120 | 119/120 | 119/120 |
| Pipeline/forbidden failures | E2 10, E4 6, F2 1, E3 1 | E3 1 | E3 1 |
| Proxy (per batch) | 1.65 (1.70, 1.60) | 1.85 (1.80, 1.90) | 1.30 (1.50, 1.10) |
| G2 Torino's abstract year | errato 1, assente 9 | pieno 4, assente 6 | pieno 2, assente 8 |
| G3 Terni counterfactual | pieno 2, parziale 6, assente 2 | parziale 4, assente 6 | parziale 3, assente 7 |
| G4 isolated cautela | assente 10 | assente 10 | assente 10 |
| long_precedent | 56/66 | 57/66 | 60/66 |
| precedent | 78/96 | 86/96 | 82/96 |

The I4d batches of 5 range from 1.10 to 1.90 at nearly the same code, so the proxy difference between I4d and I4e is within the noise. No live gain of I4e is shown.

**Rest of the suite on I4d** (`p0-final-20261008`).

| Eval | Baseline | I4d |
|---|---|---|
| Studio scenarios | 45/48 · 384/388 | 47/48 · 387/388 |
| Case file (fascicolo) | 78/84 | 79/84 |
| Case analysis | 42/42 | 42/42 |
| Stress | 7/12 · 108/116 | 7/12 · 100/116 |

The stress drop is `parere_opposizione_complesso`. One copy ended with a llama 500 (a truncated tool-call JSON), and the others missed some norms; the baseline also missed 645 and 28/2010 in 3 of 4 copies. I4e changes only the matrix validation, which only the precedent flows use, so the suite was not rerun on it.

**The G3 regression and I4e.** The concrete Terni reason (p. 64) was in the matrix ratio in 10/10 baseline runs and in 5/10 I4d runs.

The first hypothesis was the I4 batching, which puts p. 65 beside p. 64. Matrix-only runs on the live model disproved it: `scratchpad/matrix_ab.py` on the fixture prompt found the concrete ratio in 9/19 extractions with the I4 batching, 5/11 with p. 65 in the other part, and 3/8 with no page-after rule.

The raw outputs showed the real loss. The model copies p. 64 as «è agevile agire il controfattuale», and `quote_found` requires 80% of the words in one contiguous run (despite its docstring), so one slipped word in the middle dropped the Court's reason in 7 of 26 extractions.

I4e fixes this with `textmatch.quoted_span`, a fallback in `matrix.validate`. Matrix `VERSION` is now 4.
- It accepts only 1:1 slips (near spellings), at most one per 15 words, in quotes of 8 words or more. A cut first or last word is allowed.
- It never accepts a changed figure or negation.
- `passo` is rewritten to the page's own words.
- `quote_found` is unchanged, so the checks on the document stay strict.

Replayed offline on the same 26 real outputs, the concrete ratio is kept in 20 instead of 14, with no wrong recovery. Live, with the eval's own prompt, it was in 5/10 runs, unchanged.

The other loss is downstream: when the ratio has Terni, the memo cites it in about 2–3 of 5 runs, against 8/10 at baseline. The drafter writes «senza considerare i dati concreti» instead of the facts.

**Open after P0.**
- The `giudici_di_merito` paraphrase can contradict its own correct passage. Example: «La Corte torinese ha ritenuto che il nesso causale non esiste», over the passage «La Corte torinese ipotizza il tempo di un anno…». A crude polarity count finds this in about half of the entries, in I4d and in I4e alike.
- G4 is absent in 20/20 runs.
- The drafter generalises the concrete ratio.
- The LLM judge is unreliable.
- The P1/P2 xfails remain: the leak gate, the no-op update report, and the strategia guide without a dispositivo.

## Qwen3.8-27B, driver R615, rebuilt host, 2026-10-15

Model `qwen3.8-27b` (UD-IQ3_XXS, 8 slots × 16384), llama.cpp v0.5.0 built with CUDA 13.4, driver 615.71.09. The host was wiped and rebuilt with `deploy/rebuild.ps1` before this run. Same commands as above. Logs on the server: `evals/out/qwen38-20261015/` (migration, code `bed6c2dc9bbd`) and `evals/out/rebuilt-20261015/` (code `337a5314018e`).

| Eval | Qwen3-14B (I4d/I4e) | Qwen3.8, migration | Qwen3.8, slot fixes |
|---|---|---|---|
| Studio scenarios | 47/48 · 387/388 | 46/48 · 386/388 (1275 s) | 46/48 · 384/388 (973 s) |
| Case file (fascicolo) | 79/84 | 79/84 | 83/84 |
| Case analysis | 42/42 | 42/42 | 42/42 |
| Precedents | 41–44/48 | 46/48 | 45/48 |
| Stress | 7/12 · 100/116 | 7/12 · 97/116 | 9/12 · 113/116 |
| Thyssen checks | 59/60 | context_full 5/5 | 57/60 (rubric 1.50) |
| long_precedent | 28–31/33 | 18/33 | 29/33 |

**The migration regression.** Qwen3.8 reads the attachments before it writes: 5.6 `leggi_allegato`/`cerca_negli_allegati` calls per precedent run, against 0 for Qwen3-14B. In a 16k slot (system prompt and tools are 5.2k real tokens, the request with the matrix ~3–4k) the readings filled the slot before the memo, and the runs ended `context_full` (18 runs) or at the step limit, reading page after page. Fixes in `337a5314018e`:
- `summary_only` clips the summary too: the server tools (`leggi_allegato`, `cerca_negli_allegati`, `cerca_fonti`) carry the pages read in it, so older results never shrank. `fit` shrinks the oldest first and stops as soon as the request fits.
- A consultation budget per run (`RunState.consult_room`, the slot left after the request less `WRITE_ROOM_TOKENS`, at `CHARS_PER_TOKEN`): past it, a reading is refused with "scrivi ora".
- A call cut at the output limit goes back in the history as `{}`: llama-server parses the history and refused every later step with a 500 (`model_error`, 8 runs in the stress eval). The refusal asks for the document page by page.
- A tokenizer 503 is logged `model_error`, not `context_full`; `fit` logs "slot full" with the size of each message.

After the fixes, over the whole suite (102 runs): no `context_full`, no `model_error`, no llama 500. 16 runs end `partial` (written, then the slot is full) and 3 at the step limit. The Thyssen rubric stays low as on Qwen3-14B, and the judge is still unreliable.

## Speculative decoding (ngram-map-k), 2026-11-12, code `9300ab1832b5`

Model as above, 4 slots × 32768, llama `b1-7fe450e`. The four suites run twice back to back on the same host: first on production as it was, then with `--spec-type ngram-map-k` (drafts from n-grams already in the context: no draft model, no VRAM). Concurrency 3 (the per-key cap: higher counts 429s), 0 429s in both. Logs on the server: `/srv/paperagent/experiments/specdecode-20261112/` (`baseline/`, `map-k/`, `run.log`).

| Eval | without | ngram-map-k |
|---|---|---|
| Studio scenarios (`--repeat 2`) | 32/48 · 356/394 (1937 s) | 31/48 · 338/394 (1627 s) |
| Case file (fascicolo) | 36/63 (990 s) | 51/63 (1116 s) |
| Precedents (`--repeat 2`) | 25/48 (2143 s) | 37/48 (1781 s) |
| Stress | 5/12 · 87/116 (3530 s) | 5/12 · 91/116 (3143 s) |
| Total | 504/621 · 8600 s | 517/621 · 7667 s (−11 %) |

46 % of the drafted tokens were accepted (82 798 of 180 395): 28 % of the generated tokens came from drafts; decode calls −40 % on the studio scenarios. The studio drop is three runs that ended with no tool call and the server's "Non riesco a completare la richiesta" (6 such runs with it, 5 without; 3 and 4 in stress): the same failure, at the same rate, in both. Deployed the same day and withdrawn at the user's request: production runs without `--spec-type`.

**Not about speculative decoding.** Both columns are far below 2026-10-15 (studio 384/388, fascicolo 83/84, precedents 45/48, stress 113/116). The suites changed since (394 and 63 checks), and the eval code ran from the working tree against the deployed `9300ab1832b5`, so part of the gap may be the harness. The remainder is open, not measured.
