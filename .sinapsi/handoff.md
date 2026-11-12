# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## State (2026-11-12 evening, after the audit follow-up)

### Server
- Production API source is 064a9c87a693 on ssh gpu, with STREAM_REPLY=on, CASE_PREWARM=on, answerNow and progress lines. Unchanged by this patch.
- Work tree: scratchpad/work/paper_agent_server (git, branch master, NO remote).
- HEAD b4cb1dc: tests plus a comment only, so no deploy is needed. The deployed code equals 38daed5.
- Patches are exported in scratchpad/fixes-20261112-patches/ and rfc040-patches/.
- Rollback: CASE_PREWARM=off plus an api restart, or /opt/paperagent/api-backups/paperagent_server.20261112T150051Z.

### Durability risk (open, needs the user's decision)
- The only git history of the production server lives in a session scratchpad with no remote, besides the host's api-backups.
- Downloads/Daylex/paper_agent_server is not git and diverges. rfc/038 (PROPOSED) is the fix.
- Options to offer:
  - push the work tree to a private GitHub repo (needs explicit OK);
  - or rfc/038 step 1, git init at Daylex, then replace paper_agent_server with the work tree (needs confirmation for the replace).

### App
- Branch chat-typed-wide (439eaa6) in scratchpad/client: typewriter reveal plus a 760-1180 px column.
- Verified: analyze clean, 357 tests passed, web release build OK.
- NOT pushed: push to main of daylex-client only with the user's explicit OK. Then watch release.yml and web.yml and run scripts.release.verify.

### Audit facts to keep in mind
- answerNow has 0 real triggers since the deploy. It fires at the 3rd refusal, the 1st after closure, and never after a document edit (the old loop remains there).
- The CEO's real streamed runs got their first text at 17-41 s. The 3.2-10.9 s figures were synthetic benches.
- reply_provenance repaired 3 of 6 real streamed runs (2 held) against 0.8 % in evals. This is the strongest signal; streaming hides the cost.
- The warm-up runs at 17-20 chunks/s, so cases over about 3000 chunks finish warming via searches as before.
- Do not run benches on production while lawyers work. Use staging; on production only canaries, with activeRuns=0 checked.

### Fragile / avoid
- Lessons doc: append only from now on (rewrite restored 2026-11-12).
- flutter pub get rewrites the linux/macos/windows plugin registrants: never commit them.
- tests/test_qseries_place.py needs fcntl (Linux): ignore it on Windows.
- The 7 dart/admin-dist pytest failures pre-exist.

### Next priorities
1. User decisions: the server source home; the app release OK.
2. Investigate the reply_provenance repairs on the real CEO runs (which check, which text), read-only first.
3. Watch the next real runs for answerNow, held, refused and repairAttempts.
4. Consider a stop string on <tool_call> during answerNow, to keep the text before it. Unproven: test on staging.
5. Still proposed: norms card off the critical path; rfc/041.
