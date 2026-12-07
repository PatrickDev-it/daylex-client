# ADR 024 — Reusable capabilities are packages the product installs; the product keeps only adapters

## Status
accepted (27-11, rfc/061)

## Context
File reading, the in-app browser and model-provider calls were written inside the server and the app, with the
product's language, limits and names in their code. The user asked for them as general packages that any other
product could install, and for the product to be centred on them.

## Decision
- A capability another application could use is a package of its own: Python in `src/modules/<name>/`
  (`pyproject.toml`), Dart in `src/client/packages/<name>/` (`pubspec.yaml`, a `path` dependency of the app, carried
  to daylex-client by the mirror). Each has its README, version and tests run from its own folder.
- The package knows nothing of the product. Words come from a locale the caller passes (or codes the caller words);
  limits, endpoints, credentials, converters and engines are parameters, and nothing runs that the caller did not
  pass.
- The product keeps one adapter per package (`casefile/formats.py` for `doc_extract`, `features/browser/engine` for
  `embedded_browser`, `bounded_planner`'s caller for `agent_providers`) holding its language, limits and policy.
- `check.py`'s tripwire fails on a line in a package that names the product or imports its evaluations; the server's
  layer test declares each package a unit uses.

## Consequences
- A second product installs a package without the server or the app; a change to a capability is made once.
- Two places to release in step: the server installs `src/modules` (`deploy/install.sh`), the app resolves its
  packages by path, and client CI analyses and tests each package with its own lock.
- Rule of the second caller (rfc/048) stays for names inside one area only.
