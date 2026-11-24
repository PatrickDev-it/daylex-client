"""Compose a public report from a closed application vocabulary and check every returned statement."""

import asyncio
import json
from dataclasses import dataclass
from enum import Enum

from . import PlanningError


@dataclass(frozen=True)
class ReceiptReport:
    facts: tuple[Enum, ...]

    @classmethod
    def decode(cls, codes, vocabulary):
        if not isinstance(codes, list) or not 1 <= len(codes) <= len(vocabulary):
            raise ValueError("invalid receipt list")
        if any(type(code) is not str for code in codes) or len(set(codes)) != len(codes):
            raise ValueError("invalid receipt codes")
        return cls(tuple(vocabulary[code] for code in codes))

    def codes(self):
        return {"receipts": [fact.name for fact in self.facts]}

    def prompt(self):
        choices = [fact.value for fact in self.facts]
        return ("Compose the final Italian chat response. The following rows contain equivalent verified "
                "statements. Choose exactly one sentence verbatim from each row in order. Return only a JSON "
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
            if any(line not in fact.value for line, fact in zip(lines, self.facts, strict=True)):
                raise ValueError
            return lines
        except Exception:
            raise PlanningError("Report unavailable or unsupported by receipts") from None
