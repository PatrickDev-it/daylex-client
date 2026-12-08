"""A stateless planning boundary. The host owns the enum definitions and all private material.

`__all__` is the surface: these names and the `reporting` submodule, which declares its own; nothing else is a
contract."""

import asyncio
import json
import math
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

__all__ = ["Cause", "Language", "Planner", "PlanningError", "Prompted", "PublicTask", "Request", "Schedule",
           "Transport", "reporting"]


class Cause(StrEnum):
    """Why planning failed, when the transport gave no reason of its own."""

    VOCABULARY = "vocabulary"  # the caller's goals or actions are not members of its own enums
    TIMEOUT = "timeout"  # no answer within the deadline
    INVALID = "invalid"  # the answer is not a schedule, or a report, the vocabulary allows
    TRANSPORT = "transport"  # the transport failed without a closed reason


class PlanningError(Exception):
    """Safe to report by type and by `reason`. Provider responses and credentials are private.

    `reason` is a `Cause` value, or the value of the `StrEnum` a failed transport's exception carries in its own
    `reason`, such as an `agent_providers` `Failure`: only a closed vocabulary crosses, never a message."""

    def __init__(self, message: str, reason: str = Cause.TRANSPORT) -> None:
        super().__init__(message)
        self.reason = reason


class Language(StrEnum):
    ENGLISH = "English"
    ITALIAN = "Italian"


def _deadline(seconds: object) -> float:
    """`seconds` when it is a positive, finite number: a deadline is the caller's, never a default and never free text."""
    if isinstance(seconds, bool) or not isinstance(seconds, int | float) or not 0 < seconds < math.inf:
        raise ValueError("invalid deadline")
    return seconds


@dataclass(frozen=True)
class PublicTask:
    goals: tuple[str, ...]
    actions: tuple[str, ...]
    required: tuple[str, ...]
    terminal: str
    language: Language
    deadline: float

    def codes(self) -> dict:
        """What a transport relaying the request sends: the vocabulary, the language and the seconds it has to answer."""
        return {**self._vocabulary(), "language": self.language.value, "deadline": self.deadline}

    def _vocabulary(self) -> dict:
        return {"goals": self.goals, "actions": self.actions, "required": self.required, "terminal": self.terminal}

    def prompt(self) -> str:
        return ("Plan the shortest sufficient workflow for these ordered abstract goals. Select useful actions in "
                "dependency order, include all required actions, then finish with the terminal action. "
                "Use each at most once. Return only a JSON object with actions (an array of action codes) and cover "
                f"(one short {self.language.value} sentence to the colleague who asked for help. Use your "
                "own voice. Start directly with the action verb; skip introductory phrases. Describe the "
                "first useful step in everyday language, as you would to a colleague at your desk. "
                "Only describe planned work. Do not promise delivery or presume private details or feelings). "
                "No names, URLs, markup or tools.\n" + json.dumps(self._vocabulary()))


class Request(Protocol):
    """What a transport receives: a `PublicTask` or a `reporting.ReceiptReport`. Each rebuilds its own prompt, and a
    transport that relays it sends its `codes()`, from which the other side rebuilds it."""

    def prompt(self) -> str: ...


type Transport = Callable[[Request], Awaitable[str]]


@dataclass(frozen=True)
class Prompted:
    """A transport over any model that answers one prompt string, such as an `agent_providers` model."""

    model: Callable[[str], Awaitable[str]]

    async def __call__(self, request: Request) -> str:
        return await self.model(request.prompt())


async def _ask(send: Transport, request: Request, deadline: float) -> str:
    """The transport's answer to `request` within `deadline` seconds, at most 4096 characters, or a `PlanningError`
    whose reason is safe to log. Cancellation propagates to the transport."""
    try:
        async with asyncio.timeout(deadline):
            raw = await send(request)
    except PlanningError as error:
        if isinstance(error.reason, StrEnum):
            raise  # a transport relaying another planning boundary, such as an isolated worker, keeps its closed reason
        raise PlanningError("Planner unavailable", Cause.TRANSPORT) from None
    except TimeoutError:
        raise PlanningError("Planner unavailable", Cause.TIMEOUT) from None
    except Exception as error:  # noqa: BLE001 - transport exceptions can carry provider payloads.
        reason = getattr(error, "reason", None)
        raise PlanningError("Planner unavailable",
                            reason.value if isinstance(reason, StrEnum) else Cause.TRANSPORT) from None
    if not isinstance(raw, str) or len(raw) > 4096:
        raise PlanningError("Invalid answer", Cause.INVALID)
    return raw


# What the cover says when the model's own is not display-safe: neutral, and the same for every plan.
_DEFAULT_COVER = {Language.ENGLISH: "I will prepare the work in the planned order.",
                  Language.ITALIAN: "Preparo il lavoro nell’ordine previsto."}
# Letters, digits and sentence punctuation, with the dashes, quotes, parentheses, percent, slash and euro sign a sentence
# uses. A colon may not introduce a URI scheme payload: it needs a space after it. Markup, braces, square brackets,
# backticks, @ and control characters are none of them in the class.
_COVER = re.compile(r"(?:[0-9A-Za-zÀ-ÖØ-öø-ÿ ,’'.!?%/€—–«»“”\"()-]|[:;](?= )){1,200}")


@dataclass(frozen=True)
class Schedule[A: StrEnum]:
    cover: str
    actions: tuple[A, ...]


@dataclass(frozen=True)
class Planner[G: StrEnum, A: StrEnum]:
    goals: type[G]
    actions: type[A]
    terminal: A
    language: Language = Language.ENGLISH
    deadline: float = field(kw_only=True)  # seconds `plan` waits for the transport: the caller's, never a default

    def __post_init__(self):
        _deadline(self.deadline)

    async def plan(self, goals: Iterable[G], send: Transport, *, available: Iterable[A] | None = None,
                   required: Iterable[A] = ()) -> Schedule[A]:
        # Exact enum membership prevents free strings (including string subclasses) from crossing.
        selected = tuple(goals)
        allowed = tuple(self.actions if available is None else available)
        mandatory = tuple(required)
        if (not selected or any(type(item) is not self.goals for item in selected)
                or type(self.language) is not Language or type(self.terminal) is not self.actions
                or any(type(item) is not self.actions for item in (*allowed, *mandatory))
                or self.terminal not in allowed or not set(mandatory).issubset(allowed)):
            raise PlanningError("Invalid public vocabulary", Cause.VOCABULARY)
        public = PublicTask(tuple(dict.fromkeys(item.value for item in selected)),
                            tuple(item.value for item in self.actions if item in allowed),
                            tuple(item.value for item in self.actions if item in mandatory),
                            self.terminal.value, self.language, self.deadline)
        raw = await _ask(send, public, self.deadline)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"cover", "actions"}:
                raise ValueError
            cover, codes = data["cover"], data["actions"]
            if not isinstance(codes, list) or not 1 <= len(codes) <= len(self.actions):
                raise ValueError
            actions = tuple(self.actions(code) for code in codes)
            if (actions[-1] is not self.terminal or len(set(actions)) != len(actions)
                    or not set(mandatory).issubset(actions) or not set(actions).issubset(allowed)):
                raise ValueError
        except Exception:  # noqa: BLE001 - a schedule the vocabulary refuses, whatever the check that refused it.
            raise PlanningError("Invalid schedule", Cause.INVALID) from None
        # The schedule is what runs: a cover that is not display-safe is replaced, and never decides whether it does.
        shown = cover.strip() if isinstance(cover, str) and _COVER.fullmatch(cover) else ""
        return Schedule(shown or _DEFAULT_COVER[self.language], actions)
