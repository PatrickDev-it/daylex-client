# RFC 038 — Repository hygiene: one versioned root, no shadow copies, production scripts under deploy

> Status: **PROPOSED** · Classification: **LTS REQUIRED**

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

## Alternatives
- Leave as is, add excludes only: cheaper, but the next `deploy-host.py` drifts production again unseen.
- One git repo per component: duplicates the shared `deploy/` and `practices/`; rejected.

## Decision
Pending. **Every deletion and move in 2, 3 and 5, and the host step of 4, need the owner's explicit
confirmation**; 1 and the excludes of 2 are reversible and may go first.

## Consequences
- History and review become possible; a diff replaces "what did that patch change".
- Graph answers lose their duplicates; fewer near-miss edits.
- Risk: moving scripts breaks hard-coded relative paths — each moved script is run with `--help` or a dry run.
