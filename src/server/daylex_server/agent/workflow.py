"""Explicit task constraints, independent of model suggestions and repair notes.

Only unmistakable reading requests close writes. Ambiguous continuations retain
the existing workflow; absence of a keyword is not evidence of intent.
"""
from __future__ import annotations

import re

from .intents import ASKS_FOR_WORK

_READ = re.compile(r"(?i)\b(?:spiegami|spiega|riassumi|dimmi|mi dici|cosa (?:chiede|mi chiede|significa)|"
                   r"quali (?:sono|rischi)|che cosa)\b")
_NO_WRITE = re.compile(r"(?i)\b(?:non modificare|senza modificare|non cambiare|solo (?:lettura|spiegazione))\b")


def read_only(request: str) -> bool:
    if _NO_WRITE.search(request):
        return True
    return bool(_READ.search(request) and not ASKS_FOR_WORK.search(request))
