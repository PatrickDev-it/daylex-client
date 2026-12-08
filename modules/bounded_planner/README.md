# bounded-planner

This Python package converts a closed set of public goal codes into an ordered schedule.
The caller supplies reviewed enum classes, a terminal action and an async transport accepting a typed public request.
The package never accepts a task description, files, session IDs or raw execution results.
The cover sentence is untrusted display text. Callers execute only the returned enum members.

Install with `python -m pip install .`; it has no dependencies. The model comes from the caller: `Prompted(model)`
turns anything `async (str) -> str` into a transport, for example a model from the sibling `agent-providers` package.
A transport may instead receive the typed request itself and send its `codes()` elsewhere, such as to an isolated
worker process that rebuilds the request from the same enums.
Run `python -m unittest discover -s tests` from this folder.

```python
from enum import StrEnum
from agent_providers import ANTHROPIC, Remote
from bounded_planner import Planner, Prompted

class Goal(StrEnum):
    RESTORE = "restore"

class Action(StrEnum):
    CHECK_BACKUP = "check_backup"
    RESTORE = "restore"

async def plan_restore(key, model):
    transport = Prompted(Remote(ANTHROPIC, model, key, timeout=45))
    return await Planner(Goal, Action, Action.RESTORE).plan([Goal.RESTORE], transport)
```

Only ordered goal codes, the permitted action catalogue, required actions and a terminal code enter the request.
Define public enums in trusted application code. Category membership itself is visible to the provider.
An unavailable provider or invalid schedule raises `PlanningError` before the caller can execute it.
Its `reason` is safe to log. It is a `Cause` value (`vocabulary`, `timeout`, `invalid`, `transport`), or the value of
the `StrEnum` that a failed transport's exception carries in its own `reason`, such as `agent-providers`'
`rate_limit` or `truncated`. Only such a closed value crosses; a message, or a reason that is free text, never does.
A transport that relays another planning boundary, such as the isolated worker above, may raise `PlanningError`
itself: it passes unchanged, with the reason that boundary gave.
Each call is independent, with a 45-second deadline. Cancellation propagates to the transport.
`Language` names the language of the cover sentence and of the report; it is a closed set, never free text.

For a report after execution, define an enum whose values are tuples of approved equivalent sentences.
Construct a `ReceiptReport` from the proven enum members and transmit only its `codes()`.
The isolated worker reconstructs it with `ReceiptReport.decode(codes["receipts"], YourEnum, language=...)`.
Use `await report.compose(transport)` to validate the provider's chosen sentences in receipt order.
The caller derives the facts from its own acknowledgements and keeps the underlying values private.

0.2.0 moved the provider transports (`providers.SdkTransport`, `personal.PersonalClaude`) to `agent-providers`
(`Remote`, `claude_code.ClaudeCodeLogin`); wrap them in `Prompted`. Reports default to English: pass
`language=Language.ITALIAN` to keep the previous wording.

0.4.0 declares its surface: the package's `__all__` names its public names and the `reporting` submodule, which
declares `ReceiptReport`.

0.3.0 gives `PlanningError` its `reason` and the `Cause` enum. Plans and reports share one deadline and one answer
limit. The messages now tell an unavailable planner from an invalid schedule; match on `reason`, not on the text.
