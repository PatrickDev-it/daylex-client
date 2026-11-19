# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (166 lines, ~4706 tokens) to archive/session-0020.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0020.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-17T23:10 -->
## 2026-11-17T23:10 — Night 17-11 (part 1): R + rfc/046 safe package live (ffe5b9e74632), watchdog E2 live, maintenance to 09:00 UTC, switch chain running; app b2001 released (install-at-opening, what's-new)

Goal: release everything measured and pending, under maintenance until 10:00 Italian time; meanwhile the user asked for a Discord-style app update.

**Production**
- perf-r c1b5e2b (R + rfc/046 safe package, switches off) installed 21:14 UTC as ffe5b9e74632, all checks passed. Rollback: api-backups/paperagent_server.20261117T211431Z (= ab4adf63d1ce).
- Maintenance message in plain Italian (≤500 chars, the API limit); transient timer daylex-maintenance-off-1811 at 09:00 UTC.

**perf-r commits**
- c4048f0: the watchdog runs as the fixed user paperagent-watchdog. Under DynamicUser, systemctl over dbus read every unit as unknown; reproduced with systemd-run, and the test fails without the fix.
- fd7948f: deploy/api.env carries CASE_PREWARM=on, LEGAL_QUERY_PLANNING=on and SEMANTIC_AUDIT_MODE=off, as on the host.
- ad39f01: rollout-api.sh = master's.

**Watchdog (E2)**: live on the host, timer enabled, state in /run/paperagent-watchdog/state.json. WATCHDOG_STATE is in common.env, which the API reads at its next restart.

**Overnight measurement**
- Switch chain eval-chain1711 on eval 8797: off vs on5 (B1 C1 C2 C3 D2), alternated per rep, conv + cont + single suites.
- B2 (INTAKE_*) excluded: 25 s intake stalls in the dry run.
- Pass off-1: conv 15/18, cont 22/25, single 11/12, 0 errors. Its single pass overlapped (22:33-22:36) a nice-19 client build on the server.

**Client b2001** (daylex-client PR #1, bad98b4, merged with the user's OK)
- At opening the app checks for 3 s at most and installs a newer version before use, on an update screen (logo, ring, improvement count, progress).
- Windows: splash.ps1 covers the restart until the new window is up. A detached powershell never ran the script, so it starts like the installer.
- A once-per-computer what's-new popover follows the update. The notes come from release-notes.md: 1-12 "- " lines, checked by tests/test_release_notes.py and signed by sign-release.py.
- Verification:
  - Server, pinned Flutter 3.47.9: delivery 32 tests, analyze clean, 369 tests passed, Linux vault, Linux build and package.
  - PR jobs on Windows, macOS, Linux, updater and web: all green.
  - Published manifests: b2001 with the notes; archive 200.
  - Splash checked visually; it still shows with an unreadable logo.
- New user rule: client tests and builds on the Ubuntu server, then a PR for the per-OS jobs.
- Linux build deps installed with libudev-dev and libsystemd-dev pinned (avoids a systemd upgrade) and NEEDRESTART_SUSPEND=1: no service restarted.

**Open**: morning analysis and release of the positive switches; master alignment; the rfc/046 update.

<!-- sinapsi:entry 2026-11-18T00:16 -->
## 2026-11-18T00:16 — Night 18-11 (part 2): morning switch-release script dry-run tested, real-run monitor, maintenance message date fixed, R narrowed on a branch (not released), rfc/047 table fill proposed

Goal: use the wait for eval-chain1711 (ends ≈05:40 UTC) for work that needs neither the GPU nor the user's OK.

**Morning release script** (scratchpad 02b48f4b/n1811, uploaded to the host as /tmp/s1811_*)
- s1811_switches.sh [--dry-run] SWITCH... follows the 21:14 install: preconditions, planned api.env (only the 7 switch lines change, checked by a diff), and Settings' verdict on the plan from the installed package (s1811_envcheck.py).
- It then stops the eval, backs up api.env, restarts paperagent-api only and runs the checks: health, running switches, /admin, smoke_terms, in-process test run, goals with watchdog (s1811_goals.py).
- The first failed check restores api.env and restarts. The maintenance message is rewritten to promise only what is released.
- Dry runs on the host at 00:08 UTC: all five → plan ok, message 400 chars; two → ok; INTAKE_SLOT → refused rc=2.

**Monitor**: s1811_watch.py --since T --before A B prints preview runs (u_) using goals.summarize plus proceedRule, intentMs, tokens, beyond_request, salvaged, targetedRepair and refused, as counts only. Baseline 10-11..17-11 21:14: 40 runs, 75 % done, first text p50 19.6 s, duration p50 92.9 s, intentMs p50 3066.

**Maintenance message**: it said "fino a domani, mercoledì 18" after midnight. Rewritten to "fino alle 10:00 di oggi" with the same promises; timer untouched.

**R narrowed**: branch r-narrow-20261118 (2a28a01, worktree scratchpad 02b48f4b/r-narrow).
- GO_AHEAD_WORDS 12 → 4, counting words without punctuation.
- New test fails without the change.
- Suite: 981 passed; the 7 known failures are identical before and after.
- rule_cases on the 43 suite cases: fires only on A_i2, as production. Not released.

**rfc/047** (PROPOSED): table fill. Structured docx tables at ingestion; server tool compila_da_tabella expands into add_page (no app contract change); switch TABLE_FILL; synthetic 37-row eval.

**Chain**: rep 1 complete. off 48/55 (conv 15/18, cont 22/25, single 11/12); on5 53/55 (16/18, 25/25, 12/12); 0 errors. My dry runs and rule checks (nice 19, seconds, 00:08-00:14 UTC) overlapped conv-on5-2.

<!-- sinapsi:entry 2026-11-18T00:27 -->
## 2026-11-18T00:27 — Master aligned with production: subtree merge 1a3ce5b, paper_agent_server = perf-r byte for byte (SOURCE_SHA ffe5b9e74632), fast-forward, nothing else moved

Goal: the user OK'd aligning root master with production ("si puoi allineare il master"). They dropped the other three questions (watchdog alert channel, the table format for rfc/047, the r-narrow release decision): not needed, do not raise them again.

**What changed**
- Commit 1a3ce5b (parents merge-fixes-d 098e7d3 and perf-r-20261116 ad39f01), built with plumbing on a temporary index:
  - read-tree merge-fixes-d;
  - rm --cached -f paper_agent_server;
  - read-tree --prefix=paper_agent_server/ perf-r;
  - write-tree, then commit-tree.
- No checkout: avoids long Windows paths and leaves the dirty .sinapsi files untouched.
- The `-f` was needed because rm --cached compares against the worktree; it only touches the temporary index.
- Master fast-forwarded 425f3b3 → 1a3ce5b with core.longpaths=true.
- The untracked paper_agent_server/deploy/maintenance.sh was identical to perf-r's. It was backed up to scratchpad 02b48f4b/align-backup and removed before the fast-forward, which brought it back as tracked with the same content.
- The temporary branch align-master-perf-r was deleted (merged).

**Verified**
- `rev-parse 1a3ce5b:paper_agent_server` = perf-r^{tree}.
- `git diff master..1a3ce5b -- . ':!paper_agent_server'` is empty.
- master was an ancestor of 1a3ce5b, so the update was a fast-forward.
- Status outside .sinapsi is clean.
- The master working tree package imports with SOURCE_SHA ffe5b9e74632, the production source.

**Memory**: daylex-root-repo.md was rewritten: master = production, plus the re-align recipe.

**Open**: the morning switch commit on perf-r needs the same re-align, with parents master + perf-r.

<!-- sinapsi:entry 2026-11-18T01:25 -->
## 2026-11-18T01:25 — rfc/047 table fill implemented on branch table-fill-20261118 (8d6095b, TABLE_FILL off) with its night measurement script; nothing released

Goal: implement rfc/047 now on a branch with the switch off (user, 18-11 ~00:40). Measure in the next night GPU window; release only after that.
What changed (branch table-fill-20261118 on ad39f01, worktree scratchpad 02b48f4b/table-fill):
- 94daf9e:
  - ooxml.tables, sharing ooxml.read's parsing; read is byte-identical.
  - Store.tables re-reads the original from uploads by sha, so no migration.
  - series.expand: field validation, a one-pass copy, skipped/empty rows counted, 200-row cap. The series is update_page for row 1, then add_page.
  - Registry: Tool.series/switch, offers(), SERIES_TOOLS, offered(reading, settings), capability_catalog(settings). The tool is last.
  - dispatch._series: switch, alone, first_refusal, store.tables, critique.apply, expand, then every page gated. Refused whole at the first refused page.
  - run_tools streams the pages as normal app calls; the model gets counts only; run log tableFill.
  - Config TABLE_FILL (default off) in RFC046_FLAGS and deploy/api.env.
- 8d6095b:
  - evals/table_fill_e2e.py: 6 variants (base, intestazione_2, cella_vuota, conteggio_36, spazi_vuoti, precompilato). Checks: done, pages = rows, page = template with its row, 100 % exact cells, < 60 s, tableFill.
  - The test imports the table and the docx builder from the eval, and checks every variant's expected pages against expand.
  - Identical blanks are refused with how to go on.
- rfc/047 rewritten via write_doc: IMPLEMENTED, not released.
Verified:
- tests/test_table_fill.py: 14 passed.
- Windows suite: 994 passed, only the 7 known failures (Dart/ops).
- Switch off: the tool lists and the catalogue are byte-identical (check_tools.py).
- With registry/dispatcher/config stashed, the run tests fail.
- ruff clean; mypy shows no new errors.
- The eval against a fake API (scratchpad n1811/check_eval.py): perfect model all OK, one wrong page 36/37, template only 1 page.
Open:
- The real-model measurement (night window, eval instance with TABLE_FILL=on).
- Rebase onto the morning perf-r commit: deploy/api.env and test_stable_prefix will conflict.
- Chain eval-chain1711 still running (rep 2 off at 01:15). Production idle 0 runs.

<!-- sinapsi:entry 2026-11-18T01:57 -->
## 2026-11-18T01:57 — Maintenance moved to 09:30 UTC; rfc/047 morning measurement chain, release script (dry-run passed) and analysis staged on the host, under the user's full-autonomy release mandate

Goal: the user (≈01:45 UTC) gave full autonomy, with no approval needed.
- After chain1711, release the best measured version.
- Measure rfc/047 (table fill, then conv/cont) right after, and deploy it if positive.
- Maintenance may move to 09:30 UTC, and a little later is fine.
What changed:
- Maintenance timer: new transient daylex-maintenance-off-1811b at 09:30 UTC created and verified; the 09:00 timer stopped. The message now says "fino alle 10:30" (r1711_maintenance.sh on); the same text is in /tmp/s1811_msg.txt and s1811_switches.sh. The previous copies are kept as .pre-1030.
- Package 0b23574a5ef0 (table-fill 8d6095b, git archive) is staged:
  - /opt/paperagent/benchmarks/t1811 holds the package and evals;
  - continuity/code-0b23574a5ef0 is ready for eval_switch.sh;
  - the bundle is /tmp/t1811_bundle.tar.gz.
- /tmp/t1811_envcheck.py takes a package, an env and an optional overlay, and reports which switches are on and whether table fill is offered. Results:
  - old package + TABLE_FILL=on: config ok, not offered (it ignores the switch);
  - staged package: offered only with TABLE_FILL=on.
- continuity/chain_t1811.sh SWITCH...:
  - writes flags-t18/t18T and swaps the eval package;
  - runs table_fill_e2e ×REPEAT on t18T, then PASSES (default "t18T t18T": conv+cont, single on pass 1);
  - guards like chain1711 and ends with "t1811 done".
- /tmp/t1811_release.sh [--dry-run]:
  - writes TABLE_FILL=on in api.env, which the old package ignores, then runs r1711_install.sh (all checks);
  - then the running API must offer the tool with the same switches;
  - rolls back the package and api.env on failure; deletes nothing in /tmp.
  The dry run passed: on none → TABLE_FILL, offered.
- /tmp/analyse_t18.py: the fill per variant (silently wrong runs counted) plus t18 against n17 suites and run-log numbers. It runs on tonight's data.
Seen in passing:
- on5 cont firstText p50 is 73.7 s against 38.8 s off. Check this in the morning analysis: it goes against the "first text down" criterion.
- Preview runs (40, 12-13 Nov): done 30, admission 4, stuck 2, step_limit 2; search_limit refusals 21.
Open: everything runs after chain1711 ends (it should stop ≈05:05 on LAST_START 0445).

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
