# RFC 048 — Areas under src: each product opens, builds and tests on its own; the server split into leaves, slices and shells

> Status: **ACCEPTED, BUILT, RELEASED** (2026-11-19 05:53:54 UTC, SOURCE_SHA bc24101a0409; since 07:48:56 UTC
> production is ed3ca33f5bbd, rfc/047's follow-up on this layout) · Classification: **LTS REQUIRED**
> Owner's choices (2026-11-19): `src/client` mirrors `daylex-client` main byte for byte, changes are made there;
> the server is split into leaves, slices and shells now, proven identical, and released.

## Release criterion
Runtime: what ships and how it runs stay the same. The server's package changes only in the split (and the owner's
later slimming), released after its behaviour is proven identical (§Proof). `src/client` = `daylex-client` main.
The only other difference allowed is text that spells a repository path.

## Context (master 768e429)
Full inventory: `src/reports/rfc-048/inventory-before.txt` (made by `inventory.py`: every tracked hit, live vs evidence).
- `paper_agent_server/` (283 files): the agent API, subtree of perf-r = production 5b992f8b693b. It wrote into and
  read from the client shadow (`gen_dart` → `../paper_agent/lib`, `release.py`, `verify_production.py`, two tests).
- `paper_agent/` (269), `download_site/` (113): diverged shadows of daylex-client `app/` and `site/`, never released.
- `diagnostics/` (126), `docs/<dated>/` (501): the private repo's CI glue and evidence of past patches.
- `docs/adr/`, `docs/rfc/` (3): the app's decisions, written by sessions of 5 and 26 Oct; cited by 6 client comments.
- Server package: 91 modules, 408 import edges, 4 cycles. Baseline: pytest 1004 passed / 1 failed (admin build
  absent locally) / 20 skipped; ruff 5 findings.

## Layout (as built)
```
Daylex/       README.md  check.py  AGENTS.md  practices/  .sinapsi/  sinapsi.json  .gitignore  .gitattributes
  src/server/   AREA.md pyproject.toml paperagent_server/ tests/ evals/ deploy/ scripts/ contract/
  src/client/   daylex-client main bad98b4, by git subtree with its history
  src/reports/  evidence, cited by path, never run or indexed; retired/ holds the shadows and the old CI
```
- `.gitattributes` `* -text`: git never converts an ending. `.gitignore` also skips the two `tsconfig.json` that
  scip-typescript (`--infer-tsconfig`, Sinapsi's index) writes into `src/client` (ef2c6db).
- `docs/adr|rfc` → Sinapsi (adr/019, adr/020, rfc/049). Sinapsi is where decisions live; the 6 client comments
  are a client patch, not a reason to keep a second register.
- Backups leave the repo: `%LOCALAPPDATA%\Daylex\backup` (`dpapi.ps1` `$DaylexBackupFolder`). `model-bench-archive/`
  and `output/`: copied to `/srv/paperagent/experiments/workstation-20261119` (499 files, 3.1 GB, sha256 checked).
- No `src/shared`, `src/vendor`, `src/release`: nothing has a second caller across areas.

**Area contract.** `AREA.md`: owns, public surface, depends on and why, a fenced `check` block run by `check.py`
from the area's folder. The server reads no other area: `gen_dart.py --app <client>/app [--check]`.
Server public surface: HTTP routes, the NDJSON protocol, `contract/`, the module paths the host names
(`app`, `ocr_worker`, `watchdog`, `retrieval_runtime`, `backup`, `access`, `client`, `docsim`, `goals`, `protocol`,
`legal.verify|build|pipeline`), pinned by `tests/test_layers.py`; the file the host links in, `admin_dist` at the
package root, pinned by `test_operations_api` against `deploy/rollout-api.sh`.

**Server inside.** One deployable unit (`paperagent_server/`, swapped whole, SOURCE_SHA), so:
- leaves = modules `kit/<name>.py` (a folder per leaf would add nothing); one Python floor, the package's;
- slices `casefile/`, `agent/`, `operations/`, `legal/`; shells at the top; nothing imports a shell;
- `test_layers.py` (9 tests): undeclared or unused slice edge, cycle, shell import, leaf → slice, moved public path.
- The 4 cycles cut by moving the shared name to its owner, no lazy imports.

## As built
Root master: 3ccbb1c, 8299e73 (1: records → `src/reports`, `.gitattributes`), 100ef45 (2: client subtree),
0bcb8e5 (3-4: `src/server`), 00ff8ee (5: docs into Sinapsi, backups and archives out), f8d24d7 (6: `check.py`,
README, AGENTS.md "The code"), 4511e48 (re-align: `src/server` = slim cbba3d7), ef2c6db (`.gitignore`), 8e1790a
(re-align: `src/server` = fill-count-b 816aa39 = production ed3ca33f5bbd, rfc/047).
Server branch: 0ffd282, d558534, 7127cbd (no client reads; `-PackageOnly`; `gen_dart --check`) → split: 879784d
(cycles), 6e527c0 (60 modules by `git mv`), 6b04056 (`test_layers`), SOURCE_SHA 24414bff5bfd → slim-20261119
(owner's request of the same night): 1c48d57 (no `#` comments in 164 Python files, −1112 lines), fce0c14 (dead
code: `RetrievalProvider`, `build._sha256`, `RunState.is_parere`), f4deda2 (`outline.headed_pages`, once), 10789af
(backup folder), 7ef750f (comments out of 34 deploy/config files, −298) = 2f1ac384e1dc, measured; dff139a (39 tests
for `kit.identifiers`, `kit.italian`; 4 planted mutants caught); cbba3d7 (console path, §Release) = **bc24101a0409**.

## Proof — recorded output
1. Server from its folder: before 1004/1F/20s → areas 998/22s (−6 moved to `gen_dart --check`, +1 round trip,
   −2 retired with `release.py`, admin failure → pass, +1 skip where the admin build is absent, +1 module skip for
   qseries) → split 1007/22s (+9 `test_layers`), test IDs otherwise identical → slim 1007/22s → released 1047/22s
   (+39 leaf tests, +1 console path). Ruff 5 → 1 → 0 (BLE001 marked at the stream boundary; `evals/continuity.py`
   ASYNC230 ×4 placed in pyproject with reason). Client: `ci_local.sh` on main rc=0.
2. Planted unused import in a moved leaf: ruff F401 reported, removed.
3. `test_layers` green; red on each planted counter-edge.
4. SOURCE_SHA 5b992f8b693b through master steps 1-4. Split, slim and released: model-facing calls of 169 tests (1378
   calls) captured and byte-identical to 7127cbd (sha256 270aa440…); counter-proof: a byte change planted in a
   prompt-building line makes the capture differ. Constants identical but SOURCE_SHA. Comment removal: AST equal
   (Python, but `critique.judge`'s merged condition), `declare -f` equal (bash), tokens equal (PowerShell),
   `read_env_file` and `tomllib` equal. Every entry point imports in the host's api venv; `retrieval_runtime` in
   the retrieval venv. Not covered, and the cause of the first rollback: a path resolved from `__file__`.
5. No first-party binary built from this repo after step 2.
6. `rebuild.ps1 -PackageOnly` from `src/server`: 211 entries, `diff -r` clean against the old place.
7. Tripwire in `check.py`: 0 live lines, one KNOWN (below). `python check.py` on 8e1790a: rc 0.
8. `eolcheck`: every changed file's `\r\n`/`\n` counts equal to its parent's.
9. Installed package after each release = its server commit: 97 files, sha256 equal (cbba3d7, then 816aa39).

## Release
Eval instance 8797, production's flags (t18T), night 19-11, one run per suite; the reference is what production's
own packages scored on earlier nights (n17, t18*).

| suite | split 24414bff5bfd | production 5b992f8b693b | slim 2f1ac384e1dc |
|---|---|---|---|
| conv answer · carry · edit · edit s | 8/8 · 1/3 · 5/6 · 27.4 | 7/8 · 2/3 · 5/6 · 28.3 | 6/8 · 3/3 · 5/6 · 27.6 |
| single control · shift | 7/7 · 5/5 | 7/7 · 5/5 | 7/7 · 5/5 |
| table fill, 6 variants | 4 PASS, 36/43 | 5 PASS, 39/43 | 5 PASS, 40/43 |
| continuity implicit | 10/10 | 8/10 | not run |

Answer + carry is 9 for all three; 6/8 answer was seen on ffe5b9e74632 (n17-conv-on5-2). The split's fill failure
(`conteggio_36`, 36 rows copied of 37) and the slim's (`intestazione_2`, 38 pages) both occurred on 5b992f8b693b
(t18f). Within variance → released, inside maintenance, API-only restart at activeRuns 0, backup first.
- 05:48:51 first rollout (2f1ac384e1dc): `/admin` 500, `FileNotFoundError …/operations/admin_dist/login.html`.
  The split moved `operations_api` into `operations/`, and `STATIC = Path(__file__).parent / "admin_dist"` moved
  with it; the host links the console at the package root (`rollout-api.sh`, `daylex-admin-release/receive.py`).
  `rollout-api.sh`'s `/admin` check (lesson of 14-11) restored 5b992f8b693b by itself at 05:49:24 (33 s, inside
  maintenance). Fix cbba3d7: `parents[1]`, and a test reading the link from `rollout-api.sh` (red, then green);
  model calls re-captured equal. No other `__file__` path moved; no data file ships in the package.
- 05:53:54 **RELEASED bc24101a0409** (= measured 2f1ac384e1dc + that line): health ok, retrieval dense, case rrf,
  `/admin` 200, `smoke_terms`, in-process test run TESTRUN OK (done, 27.9 s), `GET /v1/admin/goals` 200.
  `paperagent-ocr` restarted with the API (health ok); the watchdog's first round on it: success; retrieval runs
  its own copy (`/opt/paperagent/retrieval/src`), untouched. Rollback: `/opt/paperagent/api-backups/
  paperagent_server.20261119T055323Z` (5b992f8b693b); the failed first stage kept as `….20261119T054851Z.failed`.
- 07:48:56 ed3ca33f5bbd (rfc/047 §19-11) over bc24101a0409, same kit (`s1911r/install-b.sh`); rollback
  `….20261119T074827Z`.

## Not verified, with reason
- Client `AREA.md` and the 6 comments citing `docs/adr`: `src/reports/rfc-048/client-adr-keys.patch` waits for the
  owner's OK (a merge to daylex-client main is a release).
- `gen_dart` header names `paper_agent_server/`: changing it rewrites the app's generated files (KNOWN in `check.py`).
- Host one-off scripts in `/tmp` (`r046s_*`, `ceo_gate_*_20261112`, `t1811_envcheck`, `s1811_envcheck`) import old
  module paths: not changed (rule: nothing in the host's /tmp is touched); they fail if rerun. The release kit's
  copies (`benchmarks/s1911r/`) use the new paths.
- Python inside `python3 -c '…'` bash strings keeps its comments: no tool proves the strip there.
- Client not slimmed (needs a release); `ruff format` not adopted (rewrites every file, no behaviour gain).
- `kit.limits` has no test of its own: `gen_dart --check` pins its values against the app.
- Host drift (found, not changed; next night): `common.env` lacks `RETRIEVAL_PORT/INDEX`; `desktop.env` absent (its
  keys come from `admin-runtime.env`, loaded only by the hand-made drop-in `80-admin.conf`); the retrieval unit
  hardcodes index and port (drop-ins 40/41 override `ExecStart`); bc234f9's deploy edits are live on the host but
  not in `src/server/deploy` (fq/bbr sysctl, `modules-load.d/paperagent-bbr.conf`, the Caddy apt repo): a rebuild
  from the repo drops them. `90-daylex-production-hold.conf` is the repo's (`deploy/production_hold.py`).

## Branches (§ close)
Closed 2026-11-19, each tip tagged `archive/<branch>`, worktrees removed: fixes-d, fixes-r, rfc043-resolved-request,
rfc044-drafts-through (in perf-r); cards/ops/perf-20261116 (re-landed flagged in perf-r); merge-fixes-d (in master);
perf-r-20261116, areas-20261119, split-20261119, slim-20261119 (ancestors of production); rfc045-conversation (C),
r-narrow-20261118, table-fill-20261118 (7bd5b8d): unreleased, to be ported onto the split; fill-count-20261119
(85ce76a, rfc/047 A, measured, not released).
Open: fill-count-b-20261119 (816aa39 = production ed3ca33f5bbd).

## Consequences
- Older sessions, RFCs and reports cite old paths: the map is in `lessons`.
- Re-align recipe uses `src/server/`. No wire, route, stored name, host unit or app data dir changed.
- A module that moves takes its `__file__` paths with it: a path the host names is a contract, pinned by a test.
