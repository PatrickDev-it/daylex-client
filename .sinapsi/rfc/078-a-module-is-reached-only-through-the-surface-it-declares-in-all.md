# RFC 078 — A module is reached only through the surface it declares in __all__

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**

## Release criterion
Public contract: each reusable module declares its surface in code; `test_a_module_is_reached_only_through_the_
surface_it_declares` (server, `tests/test_layers.py`) refuses an import past it, with planted breaches.

## Context
rfc/061 and rfc/075 say the server uses a module as any other consumer would, through its public interface. Nothing
said in code what that interface was. The server imported `agent_providers.claude_code`,
`bounded_planner.reporting`, `doc_extract.marks` (evals) and `doc_extract.samples` (tests): the READMEs documented
them, the packages' `__all__` did not name them, and the submodules declared nothing. A refactor inside a module
could break the server in a patch release with every module test green. The idea comes from the Music project
(areas reached through a declared surface, direction tests with counter-proofs).

## Proposal
- The convention doc_extract already half-followed: a package's `__all__` names its public names and its public
  submodules; a public submodule declares its own `__all__`. Nothing else is a contract.
- doc_extract 0.9.0: `marks` and `samples` join `__all__` (`samples` is not imported at package import);
  `samples.__all__`.
- agent_providers 0.3.0: `claude_code` in `__all__`, not imported by the package (it would import back, and its
  SDK is an extra); `claude_code.__all__ = ["ClaudeCodeLogin"]`.
- bounded_planner 0.4.0: `reporting` in `__all__`, likewise not imported; `reporting.__all__ = ["ReceiptReport"]`.
- page_ocr unchanged (its consumer uses only package names).
- The server's test reads every module's `__all__` from source (no import, no SDK needed), walks every import of a
  module in the area (package, scripts, evals, tests, deploy) and refuses a name outside it, a public submodule
  without `__all__`, or a path deeper than one submodule. Planted: `doc_extract.formats.read`,
  `doc_extract.guard.Budget` (public, no `__all__`), `bounded_planner._ask`, a three-level path.
- Documented in `modules/README.md` and `practices/reusable-modules.md`.

## Alternatives
- A manifest key (`[tool.*]` in each pyproject): a second statement beside `__all__`, which Python and ruff (F822,
  RUF022) already check.
- Importing every public submodule in `__init__`: a cycle for `claude_code` and `reporting`, and an import of an
  extra's SDK; ruff accepts a submodule named in `__all__` without being imported.

## Decision
Accepted with the user's OK (08-12), last of the four points.

## Consequences
- `doc_extract.guard` stays public without `__all__`; the first consumer that imports from it makes the test fail,
  and the module decides then what it exposes.
- uv.lock records the three versions; `deploy/requirements.lock` is unchanged (local packages are not exported).
