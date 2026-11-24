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


# A standalone confirmation or inspection, including its object and timing. A second
# imperative in the same turn falls outside this grammar and keeps its own intent.
_RECHECK = re.compile(
    r"(?ix)(?:(?:ne\s+)?sei\s+sicur[oa]|(?:me\s+lo\s+)?confermi)[?!. ,]*"
    r"|(?:per\s+favore\s+)?(?:puoi\s+)?(?:ri)?(?:controlla(?:re)?|verifica(?:re)?|leggi|leggere)"
    r"(?:\s+(?:tutt[oa]|bene|prima|ancora|di\s+nuovo|un['’]altra\s+volta|"
    r"(?:il|la)\s+(?:documento|bozza|risposta)|(?:il\s+)?lavoro\s+svolto|di\s+procedere))*[?!. ,]*")


def verification_request(request: str) -> bool:
    remaining = request.strip()
    matched = False
    while remaining and (match := _RECHECK.match(remaining)):
        matched = True
        remaining = remaining[match.end():].lstrip()
    return matched and not remaining


def read_only(request: str) -> bool:
    if _NO_WRITE.search(request) or verification_request(request):
        return True
    return bool(_READ.search(request) and not ASKS_FOR_WORK.search(request))
