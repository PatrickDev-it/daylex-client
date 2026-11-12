"""The reply shown while the model writes it, a verified sentence at a time (rfc/040).

The model's text of a step grows in `Draft`. Up to its last finished sentence - never inside a citation, a link, a
quotation or a bold run still open, never at a full stop a reader would not end on - it is `settled`: that prefix,
after the reply already shown in the run (`whole`), is what the second passes judge (hooks.probe) and, when they
pass, what is shown. What is shown is never taken back, so nothing reaches the lawyer that the checks have not
passed; the whole reply still passes them once more at the end.
"""

from __future__ import annotations

import re
import time

from .references import evidence_notation, resolve_keys
from .textmatch import sentence_spans

# Below this the text of a step may be the line before a tool call ("Cerco le norme."): it stays private.
NARRATION_CHARS = 280
# The checks read the whole prefix again each time: at most this often while the model writes.
PROBE_EVERY_S = 1.0
_PAIRS = (("[", "]"), ("(", ")"), ("«", "»"), ("“", "”"))
# Words a full stop shortens in legal Italian ("D.Lgs. 231/2002", "Cass. civ., sez. III", "Corte cost. Sent."): a
# capital after them does not start a sentence. Single letters ("D.", "L.", "c.c.") are never an end either.
_SHORT = frozenset({
    "all", "app", "art", "artt", "avv", "cap", "cass", "cfr", "cit", "civ", "cod", "comma", "cost", "dir", "doc", "dott",
    "ecc", "es", "gen", "lett", "lgs", "nn", "op", "ord", "pag", "pagg", "par", "pen", "pp", "proc", "prof", "reg", "rel",
    "rv", "segg", "sent", "sez", "sig", "ss", "trib", "ult", "un", "vol"})
_LAST_WORD = re.compile(r"(\w+)\.$")
_CAPITAL_NEXT = re.compile(r"\s+[A-ZÀ-Ý«“\"*]")
_LINE_END = re.compile(r"[ \t]*\n")
# A text that opens a block of its own (a heading, a list item, a table row, a quote): set apart from the text before.
_BLOCK = re.compile(r"(?:#|[-*+] |\d+[.)] |\||>)")
# A sentence this long said again is a repeat; shorter ones ("1.", "Cfr.", "Sì.") recur on their own.
_REPEAT_WORDS = 6


def _open(text: str) -> bool:
    """A citation, a link, a quotation, a bold run or a code block that this text starts and does not close."""
    return (any(text.count(a) > text.count(b) for a, b in _PAIRS) or text.count("**") % 2 == 1
            or text.count("```") % 2 == 1 or text.count('"') % 2 == 1)


def _ends(text: str, end: int) -> bool:
    """A sentence end of the splitter that is one for a reader too: the line ends there, or a capital follows a mark
    that is not the full stop of a shortened word. A file name, an address, "D.Lgs. 231" never end there."""
    rest = text[end:]
    if _LINE_END.match(rest):
        return True
    if text[end - 1] not in ".!?" or not _CAPITAL_NEXT.match(rest):
        return False
    word = _LAST_WORD.search(text[:end])
    return word is None or (len(word[1]) > 1 and word[1].lower() not in _SHORT)


def settled(text: str) -> int:
    """How much of a text still being written can be judged: up to the end of a finished sentence (the last one may
    still grow), and never inside something open. 0 when nothing can."""
    for _, end in reversed(sentence_spans(text)[:-1]):
        if _ends(text, end) and not _open(text[:end]):
            return end
    return 0


def gap(before: str, text: str) -> str:
    """What goes between the reply already shown and a text that goes on from it."""
    if not before or not text or before[-1].isspace() or text[0].isspace():
        return ""
    return "\n\n" if _BLOCK.match(text) else " "


def _key(sentence: str) -> str:
    return " ".join(sentence.split()).lower()


class Draft:
    """One step's text while the model writes it: what is ready to be judged, and what has been shown of it.

    `before` is what the lawyer already reads of the run's reply (`state.reply`): the step goes on from it, the checks
    judge the two together, and a long sentence of it said again is not shown twice. `reviewed` is a prefix of the
    step's text in the notation the checks and the reply keep.
    """

    def __init__(self, names: dict[int, str], source_ids: dict[str, str], live: bool, before: str = "") -> None:
        self.names, self.source_ids = names, source_ids
        self.live = live
        self.before = before
        self.raw = ""
        self.shown = ""  # the visible part of the judged prefix of this step, shown
        self.repeats = {_key(s) for s in _sentences(before) if len(s.split()) >= _REPEAT_WORDS}
        self._started = False  # the step's first piece carries the gap after `before`
        self._probed = 0.0

    def review(self, text: str) -> str:
        """The text as the checks and the run's reply read it."""
        return resolve_keys(evidence_notation(text, self.source_ids), self.names)

    def add(self, delta: str) -> None:
        self.raw += delta

    def stop(self) -> None:
        """Nothing more of this step is shown while it is written: a tool call is coming, or a check found something
        the whole reply's checks decide at the end."""
        self.live = False

    def ready(self) -> str | None:
        """The reviewed prefix to judge now, or None: not live, too short to tell from narration, nothing new, or
        judged less than PROBE_EVERY_S ago."""
        if not self.live or len(self.raw) < NARRATION_CHARS or time.monotonic() - self._probed < PROBE_EVERY_S:
            return None
        end = settled(self.raw)
        text = self.review(self.raw[:end]) if end else ""
        if len(self._visible(text)) <= len(self.shown):
            return None
        self._probed = time.monotonic()
        return text

    def whole(self, reviewed: str) -> str:
        """The run's reply as the lawyer would read it with `reviewed` as this step's text: what the checks judge."""
        visible = self._visible(reviewed)
        return self.before + gap(self.before, visible) + visible

    def take(self, reviewed: str) -> str | None:
        """What of `reviewed` (a judged prefix of the step's text) is new to the lawyer, "" when nothing is; None when
        the step's text no longer starts with what was shown, which the caller logs."""
        visible = self._visible(reviewed)
        if not visible.startswith(self.shown):
            return None
        piece = visible[len(self.shown):]
        if not piece.strip():
            return ""
        self.shown = visible
        if not self._started:
            self._started = True
            piece = gap(self.before, visible) + piece
        return piece

    def restart(self) -> None:
        """Take the step's text from its start again, without showing twice a sentence already shown."""
        self.repeats |= {_key(s) for s in _sentences(self.shown) if len(s.split()) >= _REPEAT_WORDS}
        self.shown = ""

    def _visible(self, text: str) -> str:
        """The text without the long sentences the lawyer already reads."""
        if not self.repeats:
            return text
        kept, last = [], 0
        for start, end in sentence_spans(text):
            kept.append(text[last:start] if _key(text[start:end]) in self.repeats else text[last:end])
            last = end
        kept.append(text[last:])
        return "".join(kept)


def _sentences(text: str) -> list[str]:
    return [text[s:e] for s, e in sentence_spans(text)]
