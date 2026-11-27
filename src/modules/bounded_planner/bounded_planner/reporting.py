"""Compose a public report from a closed application vocabulary and check every returned statement."""

import asyncio
import json
from dataclasses import dataclass
from enum import Enum
from random import SystemRandom

from . import Language, PlanningError


@dataclass(frozen=True)
class ReceiptReport:
    facts: tuple[Enum, ...]
    previous: tuple[int | None, ...] = ()
    language: Language = Language.ENGLISH

    def __post_init__(self):
        # Exact membership: a free string must not reach the prompt.
        if type(self.language) is not Language:
            raise ValueError("invalid language")

    @classmethod
    def decode(cls, codes, vocabulary, previous=None, *, language=Language.ENGLISH):
        if not isinstance(codes, list) or not 1 <= len(codes) <= len(vocabulary):
            raise ValueError("invalid receipt list")
        if any(type(code) is not str for code in codes) or len(set(codes)) != len(codes):
            raise ValueError("invalid receipt codes")
        facts = tuple(vocabulary[code] for code in codes)
        if previous is None:
            return cls(facts, language=language)
        if not isinstance(previous, list) or len(previous) != len(facts) or any(
            index is not None and (type(index) is not int or not 0 <= index < len(fact.value))
            for fact, index in zip(facts, previous, strict=True)
        ):
            raise ValueError("invalid previous wording")
        return cls(facts, tuple(previous), language)

    @classmethod
    def following(cls, facts, last_report: str, *, language=Language.ENGLISH):
        # Only exact, previously displayed alternatives influence the next wording.
        text = " " + " ".join(last_report.split()) + " "
        previous = tuple(next((i for i, line in enumerate(fact.value) if " " + line + " " in text), None)
                         for fact in facts)
        return cls(facts, previous if any(i is not None for i in previous) else (), language)

    def codes(self):
        return {"receipts": [fact.name for fact in self.facts], **({"previous": list(self.previous)} if self.previous else {})}

    def alternatives(self):
        return [tuple(line for i, line in enumerate(fact.value) if len(fact.value) == 1 or i != previous)
                for fact, previous in zip(self.facts, self.previous or (None,) * len(self.facts), strict=True)]

    def prompt(self):
        # Rotate equivalent options, without sending a user identifier or conversation history.
        choices = [SystemRandom().sample(row, len(row)) for row in self.alternatives()]
        return ("You are replying to the person waiting for this work. "
                f"Write natural, professional {self.language.value}. "
                "Read the rows together before choosing. On success, help the reader find the result. "
                "On partial delivery, separate what the reader can already use from what is still pending. "
                "On interruption, prefer a direct personal explanation to impersonal system language. "
                "Avoid repeated sentence openings. Only the supplied outcomes are known. "
                "Choose exactly one sentence verbatim from each row in order. Return only a JSON "
                'object {"sentences":[...]} without markdown. ' + json.dumps(choices, ensure_ascii=False))

    async def compose(self, send):
        try:
            async with asyncio.timeout(45):
                raw = await send(self)
            if not isinstance(raw, str) or len(raw) > 4096:
                raise ValueError
            data = json.loads(raw)
            if not isinstance(data, dict) or set(data) != {"sentences"}:
                raise ValueError
            lines = data["sentences"]
            if not isinstance(lines, list) or len(lines) != len(self.facts):
                raise ValueError
            if any(line not in row for line, row in zip(lines, self.alternatives(), strict=True)):
                raise ValueError
            return lines
        except Exception:  # noqa: BLE001 - transport exceptions can carry provider payloads.
            raise PlanningError("Report unavailable or unsupported by receipts") from None
