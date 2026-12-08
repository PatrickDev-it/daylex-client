# bounded-planner

This Python package converts a closed set of public goal codes into an ordered schedule.
The caller supplies reviewed enum classes, a terminal action and an async transport accepting a typed public request.
The package never accepts a task description, files, session IDs or raw execution results.
The cover sentence is untrusted display text. Callers execute only the returned enum members.
A cover that is not safe to display is replaced by a default sentence in its language, and the schedule stands.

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
    transport = Prompted(Remote(ANTHROPIC, model, key, timeout=25))  # the provider ends first, inside the plan's 30 s
    planner = Planner(Goal, Action, Action.RESTORE, deadline=30)
    return await planner.plan([Goal.RESTORE], transport)
```

Only ordered goal codes, the permitted action catalogue, required actions and a terminal code enter the request.
Define public enums in trusted application code. Category membership itself is visible to the provider.
An unavailable provider or invalid schedule raises `PlanningError` before the caller can execute it.
Its `reason` is safe to log. It is a `Cause` value (`vocabulary`, `timeout`, `invalid`, `transport`), or the value of
the `StrEnum` that a failed transport's exception carries in its own `reason`, such as `agent-providers`'
`rate_limit` or `truncated`. Only such a closed value crosses; a message, or a reason that is free text, never does.
A transport that relays another planning boundary, such as the isolated worker above, may raise `PlanningError`
itself: it passes unchanged if its `reason` is a member of a `StrEnum`, with the reason that boundary gave. A bare
string, which could be anything, becomes `transport`.
Each call is independent. `deadline` is the seconds `plan` and `compose` wait for the transport, and the caller's:
there is no default, and a number that is not positive and finite is a `ValueError`. A transport still running at
the deadline is cancelled, and the reason is `timeout`.
`Language` names the language of the cover sentence and of the report; it is a closed set, never free text.

The cover is accepted when it is at most 200 characters of letters, digits, spaces and the punctuation of a
sentence: `, . ; : ! ? ' ’ " “ ” « » ( ) - – — % / €`, a colon only before a space. Markup, braces, square brackets,
backticks, `@`, anything that begins a URL and control characters are none of them in it. A cover outside it is
replaced by a fixed sentence in the `Language` of the planner and the schedule is returned; only a schedule the
vocabulary refuses raises `PlanningError`.

A transport that relays a request sends its `codes()`, from which the other side rebuilds it: the vocabulary, the
`language` and the `deadline` it has. The other side ends sooner than the caller, so that its own reason crosses.

For a report after execution, define an enum whose values are tuples of approved equivalent sentences: a value that
is not a non-empty tuple of `str` is a `ValueError`, since a `StrEnum` would be read one character at a time.
Construct a `ReceiptReport` from the proven enum members and transmit only its `codes()`.
The isolated worker reconstructs it with `ReceiptReport.decode(codes, YourEnum)`, which refuses with `ValueError` a
code the enum does not have, and a language it does not know or does not find.
The model never writes a sentence. It is shown the rows of alternatives, in the order `alternatives()` gives them, and
answers `{"choices": [0, 2]}`, one index per row; `await report.compose(transport, deadline=...)` maps the indices to
the sentences in receipt order, and `choose` returns the indices, for a worker that relays them. The prompt of a report
is the same every time, and the wording rotates through `previous`, the wording shown last. Without a model, or when it
fails, `report.default()` composes the first alternative of each row that is not the wording shown last.
The caller derives the facts from its own acknowledgements and keeps the underlying values private.

0.2.0 moved the provider transports (`providers.SdkTransport`, `personal.PersonalClaude`) to `agent-providers`
(`Remote`, `claude_code.ClaudeCodeLogin`); wrap them in `Prompted`. Reports default to English: pass
`language=Language.ITALIAN` to keep the previous wording.

0.5.0 breaks the calls. `Planner(deadline=)` and `ReceiptReport.compose/choose(deadline=)` are required; there is no
built-in 45 s. `PublicTask.codes()` and `ReceiptReport.codes()` carry `language` and `deadline`, and
`decode(codes, vocabulary)` takes the whole dict and raises only `ValueError`. A model answers a report with
`{"choices":[...]}` (indices into `alternatives()`), `default()` composes it without a model, and the prompt is no
longer shuffled. The cover accepts digits and a sentence's punctuation, and an invalid cover is replaced by a default
while the schedule stands. Fact values must be non-empty tuples of `str`. A relayed `PlanningError` keeps its reason
only if it is a `StrEnum` member, otherwise `transport`.

0.4.0 declares its surface: the package's `__all__` names its public names and the `reporting` submodule, which
declares `ReceiptReport`.

0.3.0 gives `PlanningError` its `reason` and the `Cause` enum. Plans and reports share one deadline and one answer
limit. The messages now tell an unavailable planner from an invalid schedule; match on `reason`, not on the text.
