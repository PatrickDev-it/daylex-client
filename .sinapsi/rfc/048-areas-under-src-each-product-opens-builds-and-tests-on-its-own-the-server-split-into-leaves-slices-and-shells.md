# RFC 048 — Areas under src: each product opens, builds and tests on its own; the server split into leaves, slices and shells

> Status: **PROPOSED (2026-11-19)**, executed step by step below · Classification: **LTS REQUIRED**
> Owner's choices (2026-11-19): `src/client` mirrors `daylex-client` main byte for byte, changes are made there;
> the server is split into leaves, slices and shells now, proven identical, and released.

## Release criterion
Runtime: what ships and how it runs stay the same. The server's deployed package changes only in the split step,
released after its behaviour is proven identical (§Proof). `src/client` equals `daylex-client` main byte for byte.
The only other difference allowed is text that spells a repository path.

## Context — inventory (master 768e429, 2026-11-19)
Every hit, line by line: `src/reports/rfc-048/inventory-before.txt`, made by `src/reports/rfc-048/inventory.py`
(greps every tracked file, splits live files from evidence). Counts below are live files / lines.

| Folder | What it is | Who consumes it | Live paths naming it |
|---|---|---|---|
| `paper_agent_server/` 283 | ours: the agent API. Subtree of server branch perf-r = production 5b992f8b693b | host: rollout-api.sh swaps `paperagent_server/`; units name `app`, `ocr_worker`, `watchdog`, `retrieval_runtime`; `/opt/paperagent/bin/{backup,daylex}`; live eval tools (`/tmp/s1811_watch.py`, benchmarks/continuity) import `app`, `client`, `docsim`, `goals`, `protocol`; local `deploy/rebuild.ps1` tars the folder | 23 / 46: `.gitignore`, `sinapsi.json`, `desktop-qa.yml`, 4 diagnostics scripts, 2 download_site files, `deploy/{rebuild.ps1,daylex.ps1}`, `scripts/{gen_dart,release}.py`, 8 client files |
| `paper_agent/` 269 | a shadow of daylex-client `app/` (diverged: web transport, branding); never released from here | server: `scripts/gen_dart.py` writes 5 `.g.dart` into it; `scripts/release.py`, `scripts/verify_production.py`, `evals/semantic_architecture_audit.py`, `tests/test_fix_srv_b.py` read it; `download_site/build.py` | 78 / 290, mostly `package:paper_agent` imports (a package name, not a path) |
| `download_site/` 113 | a shadow of daylex-client `site/` + `scripts/windows.iss`; `tools/inno` = Inno Setup 6 (third party) | only its own `build.py`, `deploy.sh`; the live site comes from daylex-client `install-site.py` | 3 / 4 |
| `diagnostics/` 126 | the private repo's CI glue (`prepare_ci.py` exporter, `ci_*`, `test_macos_runtime.py`) + evidence (installer-smoke-*, thyssen-ab, admin-*) | `.github/workflows/desktop-qa.yml`, which runs only in PatrickDev-it/Daylex (no push since 12-11, Actions billing-blocked) | 8 / 23 |
| `docs/<dated>/`, `docs/*.txt\|json` 501 | evidence of past patches (rfc/038: records, never run) | cited by sessions, RFCs, lessons | 1 / 1 (`download_site/OPERATIONS.txt`) + 80 evidence files |
| `docs/adr/`, `docs/rfc/` 3 | shared knowledge: the app's decisions in force | cited by daylex-client `app/lib` (3 comments) | 8 / 9 |
| `.github/` | `copilot-instructions.md` (Sinapsi writes it) + `desktop-qa.yml` (the private repo's) | Copilot; the private repo | — |
| root config | `practices/`, `.sinapsi/`, `AGENTS.md`, `.claude/ .codex/ .gemini/`, `.mcp.json`, `sinapsi.json`, `.gitignore` | agents, Sinapsi | — |
| ignored | `paperagent-backup/`, `model-bench-archive/`, `output/`, zips, logs, `diagnostics/{github-source,backtest}` | nothing in git | `.gitignore` |

Outside this repo:
- `daylex-client` (public; `app/ site/ scripts/ deploy/ tests/`; release = merge to main) pins the server's contract:
  `app/lib/**.g.dart` ×5 and `app/test/fixtures/tool_cases.json`.
- PatrickDev-it/Daylex (private) holds the admin console source; its layout is the old root.
- `/opt/paperagent/src/paper_agent_server` on the host is an install path, not a repo path: it stays.

Cross-area couplings: the server writes into the client (`gen_dart` → `../paper_agent/lib`), reads client builds
(`release.py` and `verify_production.py`, superseded by daylex-client `package.py`, `sign-release.py`,
`verify-live.py`) and client sources (`test_fix_srv_b.py`, `semantic_architecture_audit.py`).
Server package: 91 modules, 408 internal import edges, 4 cycles:
- {analysis, capability, context, language, legal.router, llm, runstate, scheduler, scope, voice};
- {legal.library, legal.retrieval, legal.temporal};
- {evidence, legal.evidence, provenance};
- {config, retrieval}.
Baseline from `paper_agent_server/`: pytest 1004 passed, 1 failed (`admin_dist/login.html` absent locally, known),
20 skipped; ruff 0.16.0: 5 findings (`evals/continuity.py` ×4, `app.py:530`).

## Proposal
```
Daylex/        root: no product
  README.md  check.py (runs every area's `check` block)  AGENTS.md  practices/  docs/adr/  docs/rfc/
  .gitignore  .gitattributes (`* -text`: git never converts an ending)  sinapsi.json  agent configs
  src/server/  AREA.md pyproject.toml paperagent_server/ tests/ evals/ deploy/ scripts/ contract/
  src/client/  daylex-client main, by git subtree (its AREA.md lives there)
  src/reports/ evidence, cited by path, never indexed: docs' dated folders and files, diagnostics/, rfc-048/,
               retired/ (paper_agent/, download_site/ with tools/inno, desktop-qa.yml, server-scripts/)
```
No `src/shared`, `src/vendor` or `src/release`: nothing has a second caller across areas (the server→client
contract is files the server generates and the client pins); Inno Setup serves only the retired site; release
tooling is daylex-client `scripts/` and the server's own `deploy/`.

**Area contract.** Each area: its manifest and suite run from its folder; `AREA.md` (owns, public surface, depends
on and why, exact commands in a fenced `check` block that `check.py` runs); declared dependencies only.
- Server public surface: HTTP routes and the NDJSON protocol; `contract/`; the module paths named on the host
  (`app`, `ocr_worker`, `watchdog`, `retrieval_runtime`, `backup`, `access`, `client`, `docsim`, `goals`,
  `protocol`, `legal.verify`, `legal.build`, `legal.pipeline`), pinned by the direction test.
- `gen_dart.py --app <daylex-client>/app` writes the client's pins; nothing climbs to `../paper_agent`.
- Client: its pins are its only server dependency; its checks run on `ssh gpu` (pinned Flutter).

**Server inside.** One deployable unit: `paperagent_server/`, swapped whole and fingerprinted by SOURCE_SHA. So:
- **Leaves** `paperagent_server/kit/<name>/`: import no slice and no shell. Each has a row in the layer table:
  its third-party imports and Python floor, checked equal to its actual imports.
- **Slices** `paperagent_server/<feature>/`: state and logic of one feature; may import leaves, and a slice
  only where the table says so.
- **Shells**: the public module paths above, at the package top. Nothing in the package imports a shell.
- `tests/test_layers.py` fails on an undeclared slice edge, an unused declared edge, a cycle, a shell import,
  a leaf importing a slice, or a moved public path. Each rule gets a planted counter-edge.
- The 4 cycles are cut first, by moving the shared name to the module that owns it, never by lazy imports.
- Extract a leaf at its second caller; do not split by technical layer.

**Steps** (one commit each; `git mv`; paths fixed in the step that moves their target; no aliases):
1. `.gitattributes`; evidence → `src/reports/`.
2. `src/client` subtree; `paper_agent/`, `download_site/`, `desktop-qa.yml` → `src/reports/retired/`.
3. Server branch: drop the client couplings, `AREA.md`; master: prefix `paper_agent_server/` → `src/server/`.
4. Server split on a branch from perf-r; proofs; release; master re-aligned.
5. Tripwire, `check.py`, README, AGENTS.md "the code", `sinapsi.json`, path map in lessons and memory.

## Proof — each with command and output, recorded below as done
1. Each area from its folder: lint and suite, counts before/after, every difference explained.
2. A planted unused import in a moved leaf is reported by ruff, then removed.
3. `test_layers.py` green, and red on each planted counter-edge.
4. Server package: SOURCE_SHA unchanged by steps 1-3. Split: suite, plus the exact model-facing messages and
   tool specs for the eval cases dumped by both versions and compared byte for byte.
5. First-party binaries: none built from this repo after step 2 (the client's are built by daylex-client CI).
6. Deploys from the new place: `rebuild.ps1` and rollout bundle built in dry run, nothing uploaded.
7. No old prefix in a live tracked file outside `src/reports` and the client mirror's known lines.
8. Line endings: every changed file's `\r\n`/`\n` counts equal to its parent commit's.

**Wrong if:** a shipped file list differs; an area fails from its own folder; `test_layers.py` is red; an old
prefix is still used; a deploy cannot build; SOURCE_SHA moves before step 4; model-facing bytes differ after it.

## Alternatives
- Keep the root and add `AREA.md` files only: documents the boundaries without enforcing them.
- Move the shadows as they are (`paper_agent` → `src/client`): two clients diverging; rejected by the owner.
- Server leaves as separate distributions in a uv workspace: a second deploy unit and fingerprint, a rollout
  change, and no second caller to justify it.
- Old module paths kept as re-exports: an old layout that keeps working hides the consumers missed.

## Decision
Accepted by the owner's request of 2026-11-19 with the two choices above. Pushes to daylex-client, a client
release and a server release outside the split's own still need the owner's OK.

## Consequences
- Sessions, RFCs and reports before this RFC cite old paths: the map is in `lessons`.
- The server branch (perf-r, root = server tree) is unaffected by the root move; only master's subtree
  prefix changes, so the re-align recipe uses `src/server/`.
- Open server branches (table-fill, r-narrow, rfc04x) predate the split: they are rebased or closed in step 4.
