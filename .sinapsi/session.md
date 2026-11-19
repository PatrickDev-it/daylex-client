# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (191 lines, ~4268 tokens) to archive/session-0021.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0021.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 1 from archive/session-0021.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

<!-- sinapsi:entry 2026-11-18T09:25 -->
## 2026-11-18T09:25 — 18-11: rfc/046 switches (05:16) and rfc/047 table fill 5b992f8b693b (09:06) released after six morning measurements; master 768e429 = production; maintenance lifted 09:24 UTC

Goal: the user's full-autonomy mandate of 18-11. Release the best measured version before maintenance ends (09:30 UTC, a small delay allowed), aiming at a net gain for the agent and the API.

Switches (rfc/046):
- 05:16 UTC: /tmp/s1811_switches.sh turned B1 C1 C2 C3 D2 on, on ffe5b9e74632. B2 stays off.
- All checks passed. Numbers are in rfc/046.

Table fill (rfc/047), measured on eval 8797:
- Six rounds, each 6 made-up variants × 3: t18, t18b, t18d, t18e, t18f, t18g.
- Every silent wrong fill a round found was closed in series.expand by the next commit, each with a test that fails without it:
  - f0a8531: repeated «____» blanks;
  - 041bcfe: a sentence of blanks in one field; a title blank left unfilled; lascia_vuoti;
  - 4b41ddd: swapped columns; the words around a placeholder dropped;
  - 7f39337: a sentence of [..] placeholders; a «[nome]» title left unfilled;
  - 7bd5b8d: a data row equal to its placeholder treated as a heading.
- Choice: t18f (5b992f8b693b, 7f39337) is the only round with 0 silent wrong fills and every run under 60 s (max 40 s). Its named-field variants pass at least 2/3. Its failures are model deviations that the reply states.
- t18g (7bd5b8d) measured worse: 2 step_limit, 84 s, and one 144 s fill by hand. Not released.

Release and checks:
- Release 09:06 UTC with t1811_release.sh: api.env backup, rollout-api.sh, health, /admin 200, smoke_terms, in-process test run 34 s, goals.
- The maintenance-message rewrite got a 422 (the operations_api cap is 500 characters). Rewritten by hand at 467.
- Repo: perf-r 7587fc4 sets TABLE_FILL=on in deploy/api.env; its keys and values equal the host's. Master 768e429 is a plumbing subtree merge, and hashing the code gives 5b992f8b693b.
- Suite at 7f39337: 998 passed, plus only the 7 known failures. The eval instance was switched to 5b992f8b693b.
- At 09:24 UTC the user asked to lift maintenance early. Lifted, the 1811b timer stopped, public /v1/client/status returns 200.
- s1811_watch.py at 09:24: 0 real runs yet.

Docs and memories:
- rfc/047 rewritten as RELEASED, with the measurement table.
- Memories updated: rfc047, rfc046, root repo, pgrep self-match via the ssh command line.

Open:
- Watch the real runs (counts only).
- Re-measure 7bd5b8d together with a step_limit cure.
- Measure B2 with a single API instance.

<!-- sinapsi:entry 2026-11-18T09:38 -->
## 2026-11-18T09:38 — Qwen4-27B swap requested: its weights are not released (Qwen org newest LLM = Qwen3.8; third-party "Qwen4-27B" GGUF repos empty or mislabeled), nothing installed, production unchanged

Goal: the user asked to look online for a quantized Qwen 4 27B, equivalent to the current one, and to swap it in directly while activeRuns is 0.

Checked, via web search and the Hugging Face API at 09:30 UTC:
- The Qwen org has no Qwen4 repo. Its newest LLMs are Qwen3.8-27B (2026-08-05, plus FP8), Qwen3.8-Flash-Next and Qwen3.8-2.4T-A95B.
- unsloth and bartowski, the source of the current quant, have no Qwen4.
- The web sources agree: Qwen4-Max went out on 2026-11-16 through the API only, with no weights. Smaller open models were promised without naming the 27B or giving a date.
- Every third-party "Qwen4-27B" repo checked holds a README only (Chungulus, thefutureofai, pirahansiah, devvexus, IndrasMirror, BurntSynapse, Mirai2k). The exception is Mirai2k/Qwen4-27B-abliterated-GGUF, which holds a 9B "Abliterated" file of architecture qwen35.

Decision: nothing installed, since there is no genuine model to swap in. paperagent-llm was not touched.

Production at 09:37: 5b992f8b693b, llmBuild b1-7fe450e, activeRuns 0, maintenance off.

New memory: qwen4-availability.md. It lists what a real swap needs:
- official weights, with a GGUF from unsloth or bartowski;
- llama.cpp support;
- a lang_bias rebuild;
- a template check;
- a VRAM fit at 8×16k;
- an eval measurement before the swap.

Open: when Qwen publishes the 27B weights, take that path with the user's go-ahead (given today for the swap).

<!-- sinapsi:entry 2026-11-19T01:20 -->
## 2026-11-19T01:20 — sinapsi.json ignore: graph keeps only live code (8105 -> 4247 nodes, server nodes and SCIP edges identical, ambiguous server symbols 156 -> 8); rfc/038 step 2 done

Goal: the user asked for a deep clean of sinapsi.json `ignore`, so that query_graph, get_node, get_neighbors, the IR and the start_task map return only what reflects the live code.
Analysis (sinapsi stats --json on the live graph, scratchpad scripts an.py/inv2.py/dup.py/cmp.py):
- docs/t02-t04-2026-11-04/normattiva-terms.js, a downloaded Normattiva page script, alone was 2930 of 8105 nodes (36 %) and the top god node; the work-tree map ranked it, two regression JSONs and Inno Setup binaries.
- 156 paper_agent_server symbols were also defined in docs/ and diagnostics/ copies (dated snapshots of tests, evals, release scripts), so get_node was ambiguous on names like write, main, api.
- download_site/tools is vendored Inno Setup (99 files); diagnostics holds hash-named installer-smoke outputs and the Oct thyssen experiment.
Semantics: the binary uses the `ignore` crate; a scratch project proved gitignore syntax (/ anchors, /dir/* plus !/dir/keep/ re-includes).
Change (sinapsi.json only, uncommitted): /paper_agent/ anchored; /docs/* except docs/adr and docs/rfc; /diagnostics/* except the 4 files desktop-qa.yml runs; /download_site/tools/; test and eval fixtures; practices/000-template.md; generated AGENTS.md and its byte-identical .github/copilot-instructions.md; .mcp.json. No .gitignore rule repeated.
Verified on the live graph after the watcher rebuild:
- nodes 8105 -> 4247, edges 17580 -> 13184, artifacts 1038 -> 307;
- paper_agent_server nodes 4051 -> 4051, its SCIP edges 3901 calls + 3522 refs identical;
- ambiguous server labels 156 -> 8, the rest being real download_site and CI-script names;
- get_node("write") is now exact (access.py) and a query_graph pack on temporal obligations held only server code;
- the summary map now ranks only production files.
Recorded: rfc/038 step 2 section with the numbers; lessons line on syntax and on measuring (a scratch build --out has no SCIP, edges not comparable). The 15-11 lessons line was wrapped (same words) to meet the prose-line ceiling.
Open, not ignore-able by path: stdlib dependency nodes (json 121, pathlib 107) stay god nodes; 42 imports "assumed external, shadows a local module"; a stray "!-- sinapsi:end -->" line sits in the Sinapsi-owned summary.
