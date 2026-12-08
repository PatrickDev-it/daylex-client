# Daylex

Daylex is an application prototype in active development. The MVP is used for technical validation and private presentations. The website and browser app are configured for search-engine exclusion.

One versioned root groups the project areas (rfc/048):

- `src/server/` — the agent API (`daylex_server/`), its tests, evals, deploy and scripts. Released from its own
  branch: `deploy/rollout-api.sh` swaps the package on the host.
- `src/client/` — daylex-client main, byte for byte (git subtree). Changed in daylex-client; a merge to its main is a
  release.
- `src/reports/` — records of past work, cited by path, never run or indexed.

Beside `src/`, at the root:

- `modules/` — our own technology, independently installable capabilities, each with its own contract, version and
  tests: `agent_providers`, `bounded_planner`, `doc_extract`, `page_ocr`. They live on the shelf our projects share,
  `D:\@modules`; this folder holds links to it and `lock.json`, the release Daylex ships (rfc/112).
- `practices/`, `AGENTS.md`, `.sinapsi/` — how agents work here; decisions and history live in Sinapsi.

Each area's `AREA.md` says what it owns, what it depends on, and the commands that check it; `modules/README.md` does
the same for the modules. `python check.py` runs them from their folders, the checks that cross areas, and the
tripwire for retired paths.

**Why `modules/` sits at the root, not in `src/`.** The tree says what each piece answers to. `src/` is the product:
every area there exists for Daylex, changes with it and is judged by it. The root holds what is not the product: the
team's voice (`practices/`) and `modules/`, the technology we develop, which the product installs like any other user
would. A module filed in `src/` reads as a part of the product, and is soon written as one: shaped by our case, named
after it, reaching into an area. At the root its place states its contract: it answers to its capability, the
product reaches it only through its public API at the version it pins, and no module ever imports the product
(rfc/075).

The default installation is a personal Claude subscription experiment. A model on the dedicated host
reads private documents and conversation history and executes the selected work. The Claude Agent SDK
receives only operation codes and returns the plan and the text displayed in the app. The owner's Claude
login persists on the dedicated server. [Setup and provider options](src/server/AREA.md#personal-cloud-orchestration)
