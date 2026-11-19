# Daylex

One versioned root that holds no product (rfc/048):

- `src/server/` — the agent API (`paperagent_server/`), its tests, evals, deploy and scripts. Released from its own
  branch: `deploy/rollout-api.sh` swaps the package on the host.
- `src/client/` — daylex-client main, byte for byte (git subtree). Changed in daylex-client; a merge to its main is a
  release.
- `src/reports/` — records of past work, cited by path, never run or indexed.
- `practices/`, `AGENTS.md`, `.sinapsi/` — how agents work here; decisions and history live in Sinapsi.

Each area's `AREA.md` says what it owns, what it depends on, and the commands that check it.
`python check.py` runs them from each area's folder, the checks that cross areas, and the tripwire for retired paths.
