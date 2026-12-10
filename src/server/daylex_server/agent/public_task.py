"""The limits of a turn of the conversation with Claude, which the API and the planner worker share (rfc/113 §5), the
reasons the worker sends back instead of an answer, and the request codes the local model's intake classifies."""

from enum import StrEnum

# One budget, the API's (rfc/086): the worker ends sooner by a margin, so the innermost deadline fires first and its
# own reason is the one that crosses. The planner unit's RuntimeMaxSec is the budget plus a grace:
# tests/test_composition.py holds the unit file to it.
TURN_BUDGET = 1200  # seconds the API gives one turn with Claude, the 9B's tasks and the app's actions included
WORKER_MARGIN = 5  # the worker's deadline is the turn's less this: its start-up, then its reply on the socket
UNIT_GRACE = 5  # RuntimeMaxSec is the budget plus this: a worker that outlives its deadline is killed, not waited for
MAX_TURNS = 24  # Claude's own turns in one: each tool call it makes and reads the result of is one, the plan too
PROMPT_BYTES = 1 << 20  # the turn as Claude reads it (catalog.brief); the oldest history goes first past it
LINE_BYTES = PROMPT_BYTES + (64 << 10)  # one line on the worker's socket, the largest being the request


class WorkerReason(StrEnum):
    """Why the planner worker answered `{"error": reason}`, when the reason is not a provider's `Failure`."""

    PROFILE = "profile"  # no usable planning profile for this holder on this host
    REQUEST = "request"  # the request line is not one the worker accepts
    SILENT = "worker"  # no reply, or one that is neither an answer nor a reason


class Goal(StrEnum):
    """What a request asks for, as the local model's intake names it (scope.py)."""

    ANSWER = "answer"
    CLARIFY = "clarify"
    SUMMARIZE = "summarize"
    COMPARE = "compare"
    CALCULATE = "calculate"
    DRAFT = "draft"
    REVISE = "revise"
    ORGANIZE = "organize"
    EXPORT = "export"
    RESEARCH = "research"
