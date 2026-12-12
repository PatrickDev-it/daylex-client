"""The variables of a conversation (rfc/113 §3): what the 9B found or wrote, kept on the server with the case file
and named to Claude, which writes the names and never reads the values. The app shows each value in place of its name.

`{DOC_n}` is attachment n and `{DOCUMENTO}` the open document; `{RISPOSTA_n}` and `{NOTA_n}` are the 9B's words, an
answer and a note on its work; `{DOMANDA_n}` a question the 9B asks the lawyer, and `{VERIFICA_n}` the server's own
check of the work (the critique's points, the precedents); any other name is a value Claude asked for
(`leggi(valori=...)`). Numbers never start again within a conversation, so a name in an old reply keeps meaning what
it meant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..protocol import VARIABLE, VARIABLE_NAME

_BARE = re.compile(VARIABLE_NAME + r"\Z")
ATTACHMENT, DOCUMENT, ANSWER, NOTE, QUESTION, CHECK = "DOC", "DOCUMENTO", "RISPOSTA", "NOTA", "DOMANDA", "VERIFICA"
NUMBERED = (ANSWER, NOTE, QUESTION, CHECK)  # the names the server numbers, never Claude's
NOTE_KEY = "variables"  # the case file's note that keeps them (Store.note)


_SERVERS = re.compile(rf"{ATTACHMENT}_\d+|{DOCUMENT}|(?:{'|'.join(NUMBERED)})_\d+")
MALFORMED = "da 2 a 32 caratteri, solo MAIUSCOLE senza accenti, cifre e _, con una lettera all'inizio"
TAKEN = "già del server, che numera DOC_n, RISPOSTA_n, NOTA_n, DOMANDA_n e VERIFICA_n e tiene DOCUMENTO"


def unclaimable(name: str) -> str | None:
    """Why Claude may not give a value of its own this name, in words it reads and the log keeps; None when it may:
    the form of every name, and none the server gives. `DOC_FATTURA` is Claude's to give; `DOC_3` is not."""
    if not _BARE.match(name):
        return MALFORMED
    return TAKEN if _SERVERS.fullmatch(name) else None


@dataclass
class Variables:
    """One conversation's values, as loaded at the start of a turn; `fresh` the ones the app does not have yet."""

    values: dict[str, str] = field(default_factory=dict)
    fresh: dict[str, str] = field(default_factory=dict)

    @classmethod
    def loaded(cls, kept: Any) -> Variables:
        """From the case file's note: only string values under a valid name, whatever else it holds."""
        values = kept if isinstance(kept, dict) else {}
        return cls({k: v for k, v in values.items() if isinstance(k, str) and _BARE.match(k) and isinstance(v, str)})

    def put(self, name: str, value: str) -> str:
        self.values[name] = self.fresh[name] = value
        return name

    def numbered(self, prefix: str, value: str) -> str:
        """`value` under the next number of `prefix` (one of NUMBERED): one past the highest ever given."""
        taken = (int(m[1]) for name in self.values if (m := re.fullmatch(prefix + r"_(\d+)", name)))
        return self.put(f"{prefix}_{max(taken, default=0) + 1}", value)

    def kept(self) -> dict[str, str]:
        """What the case file keeps: the 9B's and Claude's values, never the per-turn names of the material."""
        return {k: v for k, v in self.values.items() if not re.fullmatch(rf"{ATTACHMENT}_\d+|{DOCUMENT}", k)}


def unknown(text: str, values: dict[str, str]) -> list[str]:
    """The names `text` writes that hold no value, in order, once each."""
    return list(dict.fromkeys(name for name in VARIABLE.findall(text) if name not in values))


def resolved(text: str, values: dict[str, str]) -> str:
    """`text` with each name that holds a value replaced by it, for the 9B that reads the task (rfc/113 §3)."""
    return VARIABLE.sub(lambda m: values.get(m[1], m[0]), text)
