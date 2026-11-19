# RFC 038 — Repository hygiene: one versioned root, no shadow copies, production scripts under deploy

> Status: **STEPS 1-2 DONE (2026-11-12, 2026-11-19)**, steps 3-5 PROPOSED · Classification: **LTS REQUIRED**

## Release criterion
Runtime / certifiable blocker: what reaches production must be reconstructible from one versioned tree; no
production change may live only in a dated folder under `docs/`.

## Context
Measured 2026-11-11 (the conventions audit; values are `du -sh`, `find`, `grep`):
- **No version control at the root.** `Daylex/` is not a git repository; the only `.git` is
  `diagnostics/github-source/` (18 MB, last commit `1192a84`), the exporter's staging copy. Every change
  of this patch is therefore unrecorded except in Sinapsi's log.
- **Shadow copies of the code.** The server exists three times (`paper_agent_server/`,
  `diagnostics/github-source/paper_agent_server/`, `paper_agent_server/evals/out/deployed-package/`) and the
  app twice. Sinapsi indexes all of them: `query_graph` and `get_node` return duplicates (AppLocalizations'
  hub is the github-source copy), and a grep without exclusions edits or reasons on the wrong one.
- **Production scripts in `docs/`.** 111 executable files under `docs/` (590 MB); 24 touch production
  (`ssh gpu`, `systemctl`, `/etc/paperagent`), e.g. `docs/t03-t06-t05-2026-11-04/deploy-host.py`, which wrote
  five keys into `/etc/paperagent/api.env` that `deploy/api.env` did not have. `install.sh` would have
  overwritten them and turned guided search off. Fixed in this patch (keys now in `deploy/api.env`, checked by
  `config.Settings` and `test_production_search_is_what_the_deploy_files_say`); the cause remains.
- **Retrieval unit outside the installer.** `deploy/install.sh` never installs
  `paperagent-retrieval.service`; production runs it with hand-made drop-ins `40-rfc034.conf`/`41-rfc035.conf`
  pinning generation `2942c80d…`. The repo unit now reads `RETRIEVAL_INDEX`/`RETRIEVAL_PORT` from `common.env`.
- **Artefacts at the root.** `Daylex-windows.zip` (62 MB), `Daylex-mac.zip`, 7 `grammar-*.log`,
  `paperagent-backup/` (3.3 GB), `download_site/` (456 MB), `output/`, `model-bench-archive/`.
- **Found 2026-11-12:** production's own git history lived only in a session scratchpad (no remote), and
  the local `paper_agent_server/` had diverged from production both ways. Production lacked the 11-12 Nov
  local edits listed above. The local copy lacked operations, voice (rfc/039), streaming (rfc/040) and the
  12 Nov fixes.

## Proposal
1. `git init` at `Daylex/` with a `.gitignore` for builds, logs, zips, `paperagent-backup/`, `evals/out/`,
   `.sinapsi/` machine files; first commit = the tree as it is after this patch.
2. Exclude `diagnostics/github-source/` and `evals/out/` from the Sinapsi index (or delete them: the exporter
   recreates its staging, `deployed-package` is a snapshot already on the host).
3. Move the 24 production-touching scripts that are still meant to run into `paper_agent_server/deploy/`
   (each reading ports and paths from `common.env`, as `rollout-*.sh` now do); the rest stay in `docs/` as
   records, read-only, never run.
4. `install.sh` installs `paperagent-retrieval.service`; on the host, drop-ins 40/41 are removed in the same
   step (restart of the retrieval service only, `/health` release_id checked equal before and after).
5. Root artefacts go to an archive folder outside the tree, or are deleted.

## Step 1 as done (2026-11-12, owner's OK)
- `Daylex/` is a git repo with no remote. `core.autocrlf input` is set: line endings are never rewritten on
  checkout, which matters for deploy shell scripts.
- `.gitignore` covers builds, caches, binaries, backups, `diagnostics/github-source/`, `diagnostics/backtest/`,
  `paper_agent_server/evals/out/`, and the Normattiva export job ids.
- Commit `87d6f56` is the tree as it was (90 MB tracked, local `paper_agent_server` included).
- The local `paper_agent_server` was moved to `Downloads/Daylex-archive/paper_agent_server-local-20261112`;
  its `evals/out` was copied back, ignored.
- `paper_agent_server/` is now production's full history (git subtree, commit `14088f6`).
  - Its local-only edits were three-way merged onto it, with github-source as the ancestor. Server commit
    `bc234f9`: 34 files clean, 5 resolved by hand, 17 local-only files added.
  - That merge is NOT deployed. Tag `server-deployed-064a9c87a693` marks the deployed code (`38daed5`).
  - The next rollout from this tree must review `38daed5..bc234f9`: runtime code changed, namely the
    sampling constants in llm.py, the retrieval address from RETRIEVAL_PORT and the env keys.
- Tests in the new place: 885 passed, 1 failed (the known admin_dist one). The dart-generation tests pass now,
  because `paper_agent/` sits beside the server.

## Step 2 as done (2026-11-19, owner's request)
- `github-source/` and `evals/out/` were already out through `.gitignore`, which Sinapsi's walker honours.
  `sinapsi.json` `ignore` now drops what is versioned but is not live code. Its syntax is gitignore's
  (anchoring and `!` re-inclusion tested on a scratch project); no `.gitignore` rule is repeated there.
- Out: `/paper_agent/` (shadow of `daylex-client`); `/docs/*` except `docs/adr/` and `docs/rfc/` (dated
  records, step 3); `/diagnostics/*` except the four files `.github/workflows/desktop-qa.yml` runs;
  `/download_site/tools/` (vendored Inno Setup); test and eval fixtures; `practices/000-template.md`; the
  generated `AGENTS.md`, its byte-identical `.github/copilot-instructions.md`, and `.mcp.json`.
- Measured on the live graph (`sinapsi stats --json` before and after): nodes 8105 → 4247, edges
  17580 → 13184, artifacts 1038 → 307. `paper_agent_server/` nodes 4051 → 4051, its SCIP edges
  (3901 calls, 3522 references) identical. Server symbols also defined elsewhere: 156 → 8, the rest being
  real `download_site`/CI-script names. `docs/t02-t04-2026-11-04/normattiva-terms.js` alone was 2930
  nodes (36 %) and the top god node; the work-tree map ranked it and Inno Setup binaries.
- A new dated folder in `docs/` or `diagnostics/` is out by default. A live script put there must be
  re-included by name in `sinapsi.json`, or moved under `paper_agent_server/deploy/` (step 3).

## Alternatives
- Leave as is, add excludes only: cheaper, but the next `deploy-host.py` drifts production again unseen.
- One git repo per component: duplicates the shared `deploy/` and `practices/`; rejected.

## Decision
Steps 1 and 2 done. **Every deletion and move in 3 and 5, and the host step of 4, need the owner's explicit
confirmation.** A private remote for the root repo is an open choice: a push needs the owner's OK.

## Consequences
- History and review become possible; a diff replaces "what did that patch change".
- Graph answers lose their duplicates; fewer near-miss edits.
- Risk: moving scripts breaks hard-coded relative paths — each moved script is run with `--help` or a dry run.
- `paper_agent/` (the app) still lags the client repo `daylex-client`, where releases come from. It stays
  a shadow until it is decided whether to replace it with a clone or a subtree of that repo.
