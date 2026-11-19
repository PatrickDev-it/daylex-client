# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## State (2026-11-19; production unchanged since 2026-11-18 09:37 UTC)

**Production (API)**
- paperagent-api source **5b992f8b693b** = perf-r 7587fc4 (code from 7f39337), which is R + rfc/046 + rfc/047.
- LLM: Qwen3.8-27B UD-IQ3_XXS, llama.cpp b1-7fe450e. Untouched.
- api.env:
  - ON: STABLE_HISTORY, TARGETED_REPAIR, EDIT_SCOPE, NORMS_CARD_LINES, SHORT_ANALYSIS, TABLE_FILL;
  - OFF: INTAKE_SLOT, INTAKE_PREFIX (B2).
- **Maintenance OFF since 18-11 09:24 UTC.** Timer daylex-maintenance-off-1811b is stopped. The maintenance message is capped at 500 characters (operations_api; 422 above that).
- Rollbacks. Use them under activeRuns 0 and restart the API only:
  - code: /opt/paperagent/api-backups/paperagent_server.20261118T090621Z (ffe5b9e74632);
  - /etc/paperagent/api.env.pre-t1811-20261118T090620Z: switches on, no TABLE_FILL;
  - /etc/paperagent/api.env.pre-s1811-20261118T051551Z: all switches off.
- Eval instance 8797 serves 5b992f8b693b. Other packages wait as code-<sha> dirs in benchmarks/continuity: 6296c8bc4830 = 7bd5b8d, 775f83c1f008, 4f0461a730a6, 1b4df9e5eb4b.
- Watchdog E2 and backup E3 are live. ngram off. Never put client case text in docs or logs. Delete nothing in /tmp.

**Qwen4-27B (asked by the user 18-11 09:30)**
- Not released. The Qwen org's newest LLM is Qwen3.8. Third-party "Qwen4-27B" repos are empty or mislabeled. Nothing installed.
- The user has given the go-ahead for the swap once it is real. Use official weights only, with a GGUF from unsloth or bartowski. The swap needs:
  - a llama.cpp build that supports it (deploy/host.env);
  - a lang_bias rebuild for the new vocab;
  - a chat and tool template check;
  - a VRAM fit at 8×16k with q4_0 KV;
  - an eval measurement against Qwen3.8 before the swap.
- Details are in memory qwen4-availability.md.

**Next**
1. Watch the real lawyer runs, counts only:
   `cd /tmp && sudo /opt/paperagent/api/venv/bin/python -B /tmp/s1811_watch.py --since 2026-11-18T09:24 --before 2026-11-10 2026-11-17T21:14`
   - Baseline: 40 runs, 75 % done, first text p50 19.6 s, duration p50 92.9 s.
   - Also count `tableFill` entries in the run log: rows and pages only.
2. If work-turn first text or conv duration grows on real runs, measure B1 (STABLE_HISTORY) alone first (rfc/046, Decision).
3. rfc/047 open items:
   - 7bd5b8d, the heading-row refusal, is on table-fill-20261118 and unreleased. Re-measure it together with a step_limit cure.
   - Model deviations are listed in rfc/047.
4. B2: measure only with a single API instance on llama-server.
5. Push, app release and LLM changes still need the user's OK. The Qwen4 swap is the exception, already OK'd.

**Repo**
- Root master **768e429** = production byte for byte: a subtree merge of perf-r 7587fc4, checked by hashing as app._source_sha does. No remote.
- Uncommitted on master: `sinapsi.json` (19-11 ignore clean-up, rfc/038 step 2), plus files Sinapsi's session hook rewrites (AGENTS.md, .gitignore, .gemini, .github/copilot-instructions.md). Commit only when the user asks.
- Re-align master by plumbing after each perf-r commit (memory daylex-root-repo.md).
- Worktrees:
  - perf-r-20261116 (scratchpad bf633567/perf-r) at 7587fc4: the production branch;
  - table-fill-20261118 (scratchpad 02b48f4b/table-fill) at 7bd5b8d;
  - r-narrow-20261118: leave it.
- The suite at 7f39337 passes 998 with only the 7 known failures. Use `--ignore tests/test_qseries_place.py`.

**Sinapsi index (19-11)**
- The graph holds only live code: paper_agent_server (package, tests, evals, deploy, scripts), download_site sources, the CI workflow and its 4 diagnostics scripts, practices, docs/adr and docs/rfc. 4247 nodes; server nodes and SCIP edges as before.
- A new dated folder in docs/ or diagnostics/ is out by default. A live script put there must be re-included by name in sinapsi.json or moved under paper_agent_server/deploy/.
- Never repeat a .gitignore rule in sinapsi.json. Measure a change with `sinapsi stats --json` before and after on the live graph, not on a scratch `build --out` (no SCIP there).
- Not fixable by path: stdlib dependency god nodes (json, pathlib), 42 imports "assumed external, shadows a local module".

**Eval tooling (host)**
- /tmp/t1811_release.sh: `NEW= BUNDLE= DONE=`, plus `--dry-run`. It backs up api.env, sets TABLE_FILL=on, runs r1711_install.sh with every check, and rolls back on failure.
- benchmarks/continuity/eval_switch.sh SHA: eval instance only. It refuses while `pgrep -f "[c]ontinuity.py probe"` matches, so never put that text in the ssh command line.
- evals/table_fill_e2e.py: 6 variants. Scratchpad 02b48f4b/n1811 holds dump_fill.py, analyse_t18.py, suite_cmp.py, single_cases.py, tool_rates.py and run_trace.py, all eval-only and numbers only.

**Client app**
- b2001 LIVE. Client builds and tests run on the Ubuntu server, then a PR for the per-OS jobs. Merge = release, which needs the user's OK. Never run apt without NEEDRESTART_SUSPEND=1.

**Open product issues**
- Lawyer runs 12-13 Nov (40): done 30, admission 4, stuck 2, step_limit 2; search_limit refusals 21.
- reply_provenance exhaustion; A_i1 "mi scrivi il pdf"; "[tool: create_document]" as text; page locators in .txt.

**Fragile / avoid**
- Local bash heredocs collapse backslashes: use Write/Edit, then scp. Check for CRLF before every upload.
- pgrep -f matches its own loop and the ssh command line.
- On the host, run Python from /tmp. The host venv has no pytest.
- `rm -rf` on scratch dirs is blocked: make new dirs instead.
- paperagent-llm: touch it only for the OK'd Qwen4 swap, with real weights.
