# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (191 lines, ~4268 tokens) to archive/session-0021.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0021.md is the LATEST and the only one usually worth opening. -->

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

<!-- sinapsi:entry 2026-11-19T07:55 -->
## 2026-11-19T07:55 — Night 19-11: rfc/048 areas + split + slim released (bc24101a0409 05:53, after a 33 s auto-rollback on /admin), root tidied, rfc/047 B released 07:48 (ed3ca33f5bbd: a dropped table row is now stated in the reply)

Goal: the user's three asks of the night: repo areas under src/ (rfc/048 spec), the server slimmed to the bone in production during maintenance (until 08:30 UTC), root order (backups, archives, why docs/adr|rfc), and the night spent finding the next improvements.
rfc/048 built step by step on master (8299e73 … f8d24d7): src/server (subtree of the production branch), src/client (daylex-client main subtree), src/reports (evidence); check.py with tripwire; AGENTS.md "The code". Server split into kit/ leaves + casefile/agent/operations/legal slices, 4 cycles cut, test_layers (9). Slim: no comments in 164 Python + 34 deploy files, dead code out, 39 leaf tests.
Proofs: pytest 1004/1F → 1047/22s; ruff 5 → 0; model calls of 169 tests (1378) byte-identical (capture 270aa440…, counter-planted); AST/declare -f/token equality for comment removal; package diff -r clean; installed package = commit (97 files sha256).
Night eval on 8797 (t18T): split/prod/slim within variance (answer+carry 9 each) → release. 05:48 rollout: /admin 500 (operations_api's __file__ path moved into operations/), rollout-api.sh rolled back in 33 s; fix cbba3d7 parents[1] + test reading rollout-api.sh; 05:53:54 RELEASED bc24101a0409.
Root: backups → %LOCALAPPDATA%\Daylex\backup; model-bench-archive/output → host /srv/paperagent/experiments/workstation-20261119 (sha256 manifest); docs/adr|rfc → Sinapsi adr/019, adr/020, rfc/049 (they were written in the client docs folder on 5 and 26 Oct; kept first only for 6 client comments).
Found: t18f's "0 silent" was wrong: conteggio_36 sends righe "1-36" from the user's "36" and drops a person; production 3/20 silent drops tonight.
Candidate A (85ce76a: summary + rewritten righe description): suites equal (conv 7/8 2/3 5/6, single 7/7 5/5, cont 10/10), count 13/20, 0 drops, but argument refusals 4/10 vs 0/10 and a step_limit → its pre-set rule (rule_s1911e) refused it.
Candidate B (816aa39: summary only, prompt byte-identical, capture 270aa440c6f8): rule_s1911g fixed first; 14 runs, 2 drops both stated with 37, 0 refusals, 8+2 ≥ 8 → RELEASED 07:48:56 ed3ca33f5bbd via s1911r/install-b.sh (health, /admin 200, smoke_terms, TESTRUN 25.6 s, goals); installed = 816aa39 (97 files). Eval 8797 mirrors it.
Master re-aligned: 4511e48 (slim), ef2c6db (.gitignore tsconfig), 8e1790a (B); check.py rc 0. Branches closed as archive/* tags incl. slim, fill-count (A); open fill-count-b-20261119.
Read-only host drift map for next night (see handoff). Docs: rfc/047 §19-11 (compressed context to stay in budget), rfc/048 status/branches/drift, lessons (2 lines: __file__ contract; description line is prompt).
Open: B states a dropped row but does not prevent it (~1 in 7); host drift; ports of 7bd5b8d/r-narrow/rfc045 C onto the split.

<!-- sinapsi:entry 2026-11-20T12:34 -->
## 2026-11-20T12:34 — Admin console "Come funziona": full-window lattice stage and a third view, Architettura (technical dossier), published 431ff0c

Goal: the user found the admin explainer unusable (small map boxed under titles) and asked for a near-full-screen view on a dotted/grid background, plus a third section aligning the project participants on the whole technical lifecycle, from the client request to every server part (with technical detail sufficient for the team), essential and to the point.
Where: admin source is NOT in the root repo; it lives in GitHub PatrickDev-it/Daylex paper_agent_server/admin-tools (Vue 3) + paperagent_server/admin/console.css, built into committed admin_dist. Fresh clone in this session's scratchpad.
What changed (commit 431ff0c on main, pushed):
- Stage: in the explainer the shell collapses the sidebar to a 68px icon rail (labels sr-only), the workspace becomes a full-height flex column; the map runs edge to edge on a lattice (dot every 22px, faint line every 110px, panning with the view); track summary + step detail float over the map's right edge (PANEL 420). WorkflowMap got an `inset` prop so fit/zoom/reveal use the uncovered part. Below 1121px the old flow layout stays.
- Third view "Architettura" in a shared ViewSwitch (Mappa/Elenco/Architettura; disabled while a draft is open): 5 trust zones, 27 parts, 3 flows (Una richiesta 18 hops, Aggiornamento dell'app 4, Sorveglianza e recupero 8) walked hop by hop with measured SVG connectors, a moving packet and a dossier panel per part (tech, where, role, checks, known gaps, failure behaviour, source file). Content in admin-tools/src/architecture.js, from a source-cited inventory of src/server and src/client (Explore subagent) plus host measurements in memory (SSH key-only, fail2ban, api DNS-only). Gaps stated openly (no Authenticode/notarization, local JSON and host backups unencrypted, p7m signer not verified, intent gate fail-open, whatsapp_send_message without approval).
- TrackSummary.vue extracted (map panel and list share it); explainerView/EXPLAINER_VIEWS in router.js; sortable.js now autoscrolls the nearest scrolling ancestor, not only the window (the list now scrolls inside the stage; the existing pointer-drag test failed without this).
Verified: `npx playwright test` 107 passed, 1 failed = webkit secure-cookie navigation test, known environmental (fails on main too); workflow.spec.js 36/36 in chromium, firefox, webkit incl. 4 new tests (full-window geometry, architecture flows/dossier/URL, draft lock, phone width). Build reproducible (admin_dist committed).
Published by hand (Actions still billing-blocked, runs fail in 4 s): receiver → ADMIN_RELEASE_OK 431ff0c; live link admin-assets/431ff0c639f9-dvx4f2py; https://admin.daylex.it/admin 200; index/js/css sha256 equal to the build; API untouched, maintenance false.
Open: the user has not seen it yet; architecture.js is pinned to server ed3ca33f5bbd and must follow server/host changes.

<!-- sinapsi:entry 2026-11-20T13:10 -->
## 2026-11-20T13:10 — Admin explainer polish 86c7a42: ring on step 1 again, reading sheet, focused architecture, presenter fixed; published live

Goal: the user's 2470 px screenshot showed the Elenco ring above step 1 and "mediocre" readability; asked for a UI/UX pass (Impeccable + UI UX Pro Max) and a test of every click and navigation path.
Diagnosis, reproduced by a failing test (30 px off): placeToken ran only on mount; arriving on Elenco from Mappa mounts the lane later, tokenY stayed 0.
Changes (GitHub PatrickDev-it/Daylex main 86c7a42, paper_agent_server/admin-tools + console.css):
- WorkflowView: ResizeObserver on the lane (watch on the lane ref) places the ring whenever it appears or resizes; window resize listener dropped. List content wrapped in .list-sheet (max 1400px, centred, solid ground; lattice only around it, none under 1121px).
- WorkflowMap: dimmed branches opaque with muted colours (no lattice under text); on opening, the whole map when its zoom stays >= 0.8 (READABLE), else width-first as before.
- ArchitectureView: only walked hops + current drawn (or hops touching the chosen part); path() returns the cubic's t=1/2 point so the badge sits on its line; "Torna al passo N" button; source paths break after slashes (wbr); narrow windows scroll to the dossier on pick; zone side-borders removed (detector side-tab, redundant with columns).
- Presenter: header misaligned by the global .actions margin-top 24px (measured) -> reset; larger type >= 1800px.
- App.vue: rail icons get a title when labels are hidden.
Verified: new test "every view keeps its marks..." (ring at 2470 and per track, measure, hop drawing, badge on path, back control, wbr, no sideways scroll at 2470/1440/1024/390) failed before, passes after; workflow.spec 39/39 in chromium/firefox/webkit; full suite 110/111 (known webkit secure-cookie test). Impeccable detector: remaining toast border-left (pre-existing), map-step kind edge (pre-existing, semantic), lattice advisory (user's explicit request).
Published by hand: ADMIN_RELEASE_OK 86c7a42, live /opt/paperagent/admin-assets/86c7a425da53-tfn3gkhy, every file sha256 equal to the build, manifest differs only by the receiver's asset merge (releaseAssets = our 9 assets), /admin 200. API untouched.

<!-- sinapsi:entry 2026-11-20T13:32 -->
## 2026-11-20T13:32 — Admin explainer eec8a35: lane ring concentric with every step marker (was 1px left, up to 0.5px vertical); published live

Goal: the user showed step 3's ring not concentric with its marker in the Elenco pipeline.
Measured first (probe, getBoundingClientRect, every step, widths 2470/1440/1920@1.25/1536@1.25/390@3): ring centre -1.00px horizontally on every step everywhere, 0 or +0.5px vertically on some rows.
Causes: the ring's x was assumed (left:-4px for a marker at x=0) but the marker starts 1px right (button border); y summed integer offsetTop through offsetParents (rounded). The 86c7a42 test allowed a 1.5px sum, so it let this pass.
Fix (WorkflowView.placeToken): both axes from the marker's own box relative to the lane, to the subpixel, minus the computed transform of its li (TransitionGroup translation while a reordered row slides); token rendered with translate(x,y), CSS .lane-token left/top -20px.
Verified: probe 0.00,0.00 on every step at all five size/scale combinations; 6x enlarged crop of step 3 at 125% shows an even gap. Tests: each axis < 0.25px on step 1 after arriving from Mappa, per track, on every step, and after a keyboard reorder; workflow+experience 60/60 in three browsers; ring tests --repeat-each=4 24/24. One 1.57px reading appeared in the first three-browser run and never again in 24 repeats (unexplained, now guarded by the 0.25px test).
Published by hand: ADMIN_RELEASE_OK eec8a35, live /opt/paperagent/admin-assets/eec8a35e10a7-h1q4ytbg, every file sha256 equal, releaseAssets = built assets, /admin 200. API untouched.
