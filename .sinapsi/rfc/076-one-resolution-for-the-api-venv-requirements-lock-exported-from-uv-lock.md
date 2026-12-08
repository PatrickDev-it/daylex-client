# RFC 076 — One resolution for the API venv: requirements.lock exported from uv.lock

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**

## Release criterion
Runtime: the API venv on the host holds exactly what `uv.lock` resolved, every third-party package pinned and hashed,
the SDKs of `agent_providers` included. `python scripts/lock.py --check` and `uv lock --check` are in the server's
check block.

## Context
rfc/066 left two locks: `uv.lock` (development, Windows) and `deploy/requirements.lock` (production, 20 hashed pins),
with 12 of the 20 pins apart (fastapi 0.165.2 against 0.141.1). The modules `deploy/modules.txt` named were installed
on the host with their extras under `--constraint` of the 20 pins: the dependency trees of anthropic, openai,
google-genai and claude-agent-sdk (about 40 packages) were resolved at install time, unpinned and unhashed. A Windows
pass did not prove the host's versions, and two installs a week apart could differ. The idea comes from the Music
project's rfc/010 (one resolution for the whole workspace).

## Proposal
- `pyproject.toml` names the modules the API imports as dependencies, with the extras it uses
  (`doc-extract[ole,heic,pdf]`, `agent-providers[anthropic,openai,gemini,claude-code]`, `bounded-planner`), each with a
  `path` source to `../../modules/<folder>` (rfc/075). `uv.lock` is the one resolution: 79 packages.
- `deploy/requirements.lock` is generated: `python scripts/lock.py` runs `uv export --frozen --no-emit-project
  --no-emit-local --no-dev --no-header` (59 packages, 888 hashes) under a fixed header. `--check` refuses a stale file.
- `install.sh`: `uv pip sync --require-hashes requirements.lock` (the venv holds the lock and nothing else), then the
  server and the modules.txt folders `--no-deps`, then `uv pip check`. `check.py --host` does the same, with uv on
  PATH for the check block; the test tools stay under the lock's pins as constraint.
- `modules.txt` keeps the folders only; the extras are pyproject's. `test_layers` holds it to pyproject's path
  sources both ways, with a planted counter-proof.

## Alternatives
- A root uv workspace over server and modules (Music's shape): one consumer only, and the modules would gain a
  project parent they must not know (rfc/061). Rejected for now.
- Constraining uv.lock to requirements.lock with a test (rfc/066's proposal): keeps two sources. Rejected.
- Moving to uv.lock's newer versions: untested on the host. The seed kept the production pins (below).

## Decision
Accepted with the user's OK (08-12). Seeded once: `uv lock` with the 20 pins as temporary
`constraint-dependencies`, removed; a second `uv lock` kept every version (only the manifest block changed). The 20
production versions are unchanged; the SDK extras keep their `==` pins. Upgrades from now on: `uv lock
--upgrade-package X`, then `python scripts/lock.py`.

## Consequences
- The OCR worker keeps `deploy/ocr-requirements.lock` (CPython 3.13 for Paddle, rfc/060 §6); the retrieval venv keeps
  `deploy/retrieval-requirements.txt` (no pydantic). Both remain separate lists.
- `uv sync --locked --extra test` on Windows now installs the SDKs too (claude-agent-sdk bundles its binary).
- bootstrap.sh's tools venv installs the whole export (SDKs included): heavier, still hashed.
- rfc/066's open point (two locks) is closed by this RFC.
