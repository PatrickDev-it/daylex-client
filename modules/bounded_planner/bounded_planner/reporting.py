"""Compose a public report from a closed application vocabulary. A model only chooses among approved sentences, by
index: it never writes one."""

__all__ = ["ReceiptReport"]

import json
from dataclasses import dataclass, replace
from enum import Enum

from . import Cause, Language, PlanningError, _ask, _deadline


@dataclass(frozen=True)
class ReceiptReport:
    facts: tuple[Enum, ...]
    previous: tuple[int | None, ...] = ()
    language: Language = Language.ENGLISH
    deadline: float | None = None  # set when a model is asked, so that `codes()` tells a relayed worker how long it has

    def __post_init__(self):
        # Exact membership: a free string must not reach the prompt.
        if type(self.language) is not Language:
            raise ValueError("invalid language")
        if self.deadline is not None:
            _deadline(self.deadline)
        # A fact's wording is a tuple of sentences: a `StrEnum` value, a str, would be read one character at a time.
        if any(not isinstance(fact, Enum) or type(fact.value) is not tuple or not fact.value
               or any(type(line) is not str for line in fact.value) for fact in self.facts):
            raise ValueError("invalid receipt wording")

    @classmethod
    def decode(cls, codes, vocabulary):
        """The report `codes()` described, or `ValueError`: a code `vocabulary` does not have, a language or a
        previous wording it does not allow."""
        if (not isinstance(codes, dict) or not {"receipts", "language"} <= set(codes)
                or not set(codes) <= {"receipts", "previous", "language", "deadline"}):
            raise ValueError("invalid receipt request")
        names, previous = codes["receipts"], codes.get("previous")
        if not isinstance(names, list) or not 1 <= len(names) <= len(vocabulary):
            raise ValueError("invalid receipt list")
        if any(type(code) is not str for code in names) or len(set(names)) != len(names):
            raise ValueError("invalid receipt codes")
        try:
            facts = tuple(vocabulary[code] for code in names)
            language = Language(codes["language"])
        except (KeyError, ValueError):
            raise ValueError("invalid receipt codes") from None
        if previous is not None and (not isinstance(previous, list) or len(previous) != len(facts) or any(
            index is not None and (type(index) is not int or not 0 <= index < len(fact.value))
            for fact, index in zip(facts, previous, strict=True)
        )):
            raise ValueError("invalid previous wording")
        return cls(facts, tuple(previous or ()), language, codes.get("deadline"))

    @classmethod
    def following(cls, facts, last_report: str, *, language=Language.ENGLISH):
        # Only exact, previously displayed alternatives influence the next wording.
        text = " " + " ".join(last_report.split()) + " "
        previous = tuple(next((i for i, line in enumerate(fact.value) if " " + line + " " in text), None)
                         for fact in facts)
        return cls(facts, previous if any(i is not None for i in previous) else (), language)

    def codes(self):
        return {"receipts": [fact.name for fact in self.facts],
                **({"previous": list(self.previous)} if self.previous else {}), "language": self.language.value,
                **({"deadline": self.deadline} if self.deadline is not None else {})}

    def alternatives(self):
        return [tuple(line for i, line in enumerate(fact.value) if len(fact.value) == 1 or i != previous)
                for fact, previous in zip(self.facts, self.previous or (None,) * len(self.facts), strict=True)]

    def default(self):
        """The report without a model: for each fact, its first alternative that is not the wording shown last."""
        return [row[0] for row in self.alternatives()]

    def prompt(self):
        # The rows in the order `alternatives()` gives them, so that an index means the same on both sides, and the
        # same report sends the same prompt. The wording rotates through `previous`, with no identifier or history.
        return ("You are replying to the person waiting for this work. "
                f"Write natural, professional {self.language.value}. "
                "Read the rows together before choosing. On success, help the reader find the result. "
                "On partial delivery, separate what the reader can already use from what is still pending. "
                "On interruption, prefer a direct personal explanation to impersonal system language. "
                "Avoid repeated sentence openings. Only the supplied outcomes are known. "
                "Choose exactly one sentence from each row in order, and answer with its position in the row, "
                'counting from 0. Return only a JSON object {"choices":[...]} with one integer per row, without '
                "markdown. " + json.dumps(self.alternatives(), ensure_ascii=False))

    async def choose(self, send, *, deadline):
        """The model's choice within `deadline` seconds: one index into each row of `alternatives()`."""
        raw = await _ask(send, replace(self, deadline=_deadline(deadline)), deadline)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"choices"}:
                raise ValueError
            choices, rows = data["choices"], self.alternatives()
            if not isinstance(choices, list) or len(choices) != len(rows):
                raise ValueError
            if any(type(i) is not int or not 0 <= i < len(row) for i, row in zip(choices, rows, strict=True)):
                raise ValueError
            return choices
        except Exception:  # noqa: BLE001 - a report the receipts do not support, whatever the check that refused it.
            raise PlanningError("Report unsupported by receipts", Cause.INVALID) from None

    async def compose(self, send, *, deadline):
        """The sentences the model chose, in receipt order, or a `PlanningError`: `default()` is the caller's fallback."""
        return [row[i] for i, row in zip(await self.choose(send, deadline=deadline), self.alternatives(), strict=True)]
