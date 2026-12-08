# Use uv for the Daylex API environment

## Status

Implemented and committed in 11b57dc (08-12). `check.py --host` installs with uv in ce6cd61.

## Decision

Use uv for the local API environment and for deployment installation. Preserve the existing hash-pinned Linux inputs.
Declare the Windows timezone data and the document-reader extras needed by the tests.
Write frozen evaluation JSON with LF so that Windows and Linux generate the same byte hashes.

## Verification

The Windows run passed 1,757 tests and skipped 40. The deployment script passed bash syntax validation.
The existing Linux requirements resolved in a uv dry run with required hashes. No deployment was performed.

Verified again on 08-12:
- **Windows (uv 0.11.31).** `uv sync --locked --extra test` hardlinks from `DevCache\shared\uv` (`%APPDATA%\uv\uv.toml`
  sets its cache-dir).
- **Trainer, install.sh's API steps (uv 0.13.1 as host.env pins it).** The 20 pins came out exact and `uv pip check`
  was clean.
- **Trainer, the uv.lock environment.** 1789 passed and ruff was clean.
- **Trainer, `check.py --host` with uv.** Green: 1789 passed, 19 skipped.

## Open

uv.lock (the development environment) and requirements.lock (production) are two locks. 12 of the 20 production pins
resolve newer in uv.lock, for example fastapi 0.165.2 against 0.141.1 and starlette 1.10.0 against 1.7.0. On those
versions, starlette warns that httpx is deprecated in TestClient.

The gate stays on the production pins, because check.py installs requirements.lock. A pass on Windows therefore does
not prove the production versions.

To align them, constrain uv.lock to requirements.lock and add a test that the two agree. That is left to the user.

## Lesson

uv.lock records the version of a module it installs from its folder. A module version raised without `uv lock` makes
`uv sync --locked` refuse; test_layers now catches it.
