# bounded-planner

This Python package converts a closed set of public goal codes into an ordered schedule.
The caller supplies reviewed enum classes, a terminal action and an async transport accepting a typed public request.
The package never accepts a task description, files, session IDs or raw execution results.
The cover sentence is untrusted display text. Callers execute only the returned enum members.

Install with `python -m pip install .`. Install `.[claude]`, `.[codex]` or `.[gemini]` for an SDK transport.
The `personal` extra runs the official Claude Agent SDK with the owner's existing native login.
Use `PersonalClaude(model, config_dir)` in a process isolated from private material. Its model calls have no tools.
Run `python -m unittest discover -s tests` from this folder.

```python
from enum import StrEnum
from bounded_planner import Planner
from bounded_planner.providers import Provider, SdkTransport

class Goal(StrEnum):
    RESTORE = "restore"

class Action(StrEnum):
    CHECK_BACKUP = "check_backup"
    RESTORE = "restore"

async def plan_restore(key, model):
    transport = SdkTransport(Provider.CLAUDE, model, key)
    return await Planner(Goal, Action, Action.RESTORE).plan([Goal.RESTORE], transport)
```

Only ordered goal codes, the permitted action catalogue, required actions and a terminal code enter the request.
Define public enums in trusted application code. Category membership itself is visible to the provider.
An unavailable provider or invalid schedule raises `PlanningError` before the caller can execute it.
Each call is independent, with a 45-second deadline. Cancellation propagates to the transport.


For a report after execution, define an enum whose values are tuples of approved equivalent sentences.
Construct a `ReceiptReport` from the proven enum members and transmit only its `codes()`.
The isolated worker reconstructs it with `ReceiptReport.decode(codes["receipts"], YourEnum)`.
Use `await report.compose(transport)` to validate the provider's chosen sentences in receipt order.
The caller derives the facts from its own acknowledgements and keeps the underlying values private.
