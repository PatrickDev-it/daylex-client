# Install web tooling dependencies with pnpm

## Status

Implemented and committed in 11b57dc (08-12).

## Decision

Use pnpm 10.26.2 to install the client web tooling from the shared Windows store.
Preserve the resolved npm versions and registry checksums.

## Verification

The imported lock preserved 14 package versions and hashes. The frozen install and all 11 Node tests passed.

On 08-12 the Windows store-dir was `DevCache\shared\pnpm`, a junction to `AppData\Local\pnpm\store`. node_modules
hardlinked from it, `pnpm store status` reported the store untouched, and an offline reinstall reused 4 packages and
downloaded none.

On the trainer, Node 22.13.0 (its SHA256 checked) ran a frozen install from an isolated store in /tmp. All 11 tests
passed. The tests import `src/client/app/web` and `src/client/scripts/web-service-worker.js`, so a copy of
web-tools alone fails 3 of the 11.
