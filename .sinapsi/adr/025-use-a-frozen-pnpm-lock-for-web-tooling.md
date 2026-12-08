# Use a frozen pnpm lock for web tooling

## Decision

- The client web tooling installs through the shared pnpm store.
- The old npm lock and new pnpm lock agree on all 14 registry versions and checksums.
- The frozen install and all 11 Node tests passed in staging on C:.
- The old lock is archived on C:. No app source or deployment settings changed.
