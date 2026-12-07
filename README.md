# Daylex

Daylex is an application prototype in active development. The MVP is used for technical validation and private presentations. The website and browser app are configured for search-engine exclusion.

One versioned root groups the project areas (rfc/048):

- `src/server/` — the agent API (`daylex_server/`), its tests, evals, deploy and scripts. Released from its own
  branch: `deploy/rollout-api.sh` swaps the package on the host.
- `src/client/` — daylex-client main, byte for byte (git subtree). Changed in daylex-client; a merge to its main is a
  release.
- `src/reports/` — records of past work, cited by path, never run or indexed.
- `src/modules/` — independently installable capabilities, each with its own contract and tests.
- `practices/`, `AGENTS.md`, `.sinapsi/` — how agents work here; decisions and history live in Sinapsi.

Each area's `AREA.md` says what it owns, what it depends on, and the commands that check it.
`python check.py` runs them from each area's folder, the checks that cross areas, and the tripwire for retired paths.

The default installation is a personal Claude subscription experiment. A model on the dedicated host
reads private documents and conversation history and executes the selected work. The Claude Agent SDK
receives only operation codes and returns the plan and the text displayed in the app. The owner's Claude
login persists on the dedicated server. [Setup and provider options](src/server/AREA.md#personal-cloud-orchestration)
