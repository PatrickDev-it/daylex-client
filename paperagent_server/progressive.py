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
# The text is looked at again at most this often while the model writes, and the checks read it whole each time.
PROBE_EVERY_S = 1.0
_PAIRS = (("[", "]"), ("(", ")"), ("«", "»"), ("“", "”"))
# Words a full stop shortens in legal Italian ("D.Lgs. 231/2002", "Cass. civ., sez. III", "dr. Rossi"): a capital
# after them does not start a sentence. Neither does one after a single letter ("D.", "c.c.") or after a capitalised
# word of up to five letters ("Cons. Stato", "Soc. Edilnord", "Gazz. Uff.", "SS.UU."): a short name that does end a
# sentence ("a Roma.") only delays the piece to the next end.
_SHORT = frozenset({
    "all", "app", "arch", "art", "artt", "att", "avv", "cap", "cass", "cd", "cfr", "circ", "cit", "civ", "cod", "comma",
    "cons", "cost", "cpv", "dir", "disp", "doc", "dott", "dr", "ecc", "es", "fall", "gazz", "gen", "geom", "giud",
    "giust", "ing", "lett", "lgs", "min", "mod", "nn", "on", "op", "ord", "pag", "pagg", "par", "pen", "pp", "pres",
    "proc", "prof", "prot", "prov", "rag", "reg", "rel", "rep", "ris", "rv", "segg", "sent", "sez", "sig", "sigg", "soc",
    "ss", "tel", "trib", "uff", "ult", "un", "vol", "vs"})
_SHORT_NAME = 5
_LAST_WORD = re.compile(r"(\w+)\.$")
_CAPITAL_NEXT = re.compile(r"\s+[A-ZÀ-Ý«“\"*]")
_LINE_END = re.compile(r"[ \t]*\n")
# A line that is only a list marker or a heading's number so far ("10.", "IV.", "b)", "## 3.10."): it has not begun.
_MARKER_ONLY = re.compile(r"(?:^|\n)[ \t]*(?:#{1,6}[ \t]+)?(?:\*\*)?(?:\d+(?:\.\d+)*|[IVXLCDM]+|[ivxlcdm]+|[A-Za-z])[.)]$")
# A text that opens a block of its own (a heading, a list item, a table row, a quote) or a line that is one, or a
# bold title alone on its line: what follows it, or what it follows, is set apart.
_BLOCK = re.compile(r"(?:#|[-*+•–] |\d+[.)] |[A-Za-z][.)] |\||>)")
_TITLE = re.compile(r"\*\*[^*]+\*\*:?")
# A sentence this long said again is a repeat; shorter ones ("Cfr. sopra.", "Sì.") recur on their own.
_REPEAT_WORDS = 6


def _open(text: str) -> bool:
    """A citation, a link, a quotation, a bold run or a code block that this text starts and does not close."""
    return (any(text.count(a) > text.count(b) for a, b in _PAIRS) or text.count("**") % 2 == 1
            or text.count("```") % 2 == 1 or text.count('"') % 2 == 1)


def _ends(text: str, end: int) -> bool:
    """A sentence end of the splitter that is one for a reader too: the line ends there, or a capital follows a mark
    that is not the full stop of a shortened word. A file name, an address, "D.Lgs. 231", a bare "10." never end."""
    head, rest = text[:end], text[end:]
    if _MARKER_ONLY.search(head):
        return False
    if _LINE_END.match(rest):
        return True
    if head[-1] not in ".!?" or not _CAPITAL_NEXT.match(rest):
        return False
    word = _LAST_WORD.search(head)
    if word is None:
        return True
    w = word[1]
    return not (len(w) == 1 or w.lower() in _SHORT or (w[0].isupper() and len(w) <= _SHORT_NAME))


def reader_spans(text: str) -> list[tuple[int, int]]:
    """The sentences a reader sees: the splitter's, joined where the sentence goes on (`_ends`)."""
    out: list[tuple[int, int]] = []
    goes_on = False
    for start, end in sentence_spans(text):
        if out and goes_on:
            out[-1] = (out[-1][0], end)
        else:
            out.append((start, end))
        goes_on = not _ends(text, end)
    return out


def settled(text: str) -> int:
    """How much of a text still being written can be judged: up to the end of a finished sentence (the last one may
    still grow), and never inside something open. 0 when nothing can."""
    for _, end in reversed(reader_spans(text)[:-1]):
        if not _open(text[:end]):
            return end
    return 0


def gap(before: str, text: str, apart: bool = False) -> str:
    """What goes between the reply already shown and a text that goes on from it: a blank line when either side is
    a block of its own or the text is a new turn (`apart`, after a tool call), else a space."""
    if not before or not text.strip() or before[-1] == "\n" or text[0] == "\n":
        return ""
    last = before.rsplit("\n", 1)[-1].lstrip()
    if apart or _BLOCK.match(text.lstrip(" \t")) or _BLOCK.match(last) or _TITLE.fullmatch(last):
        return "\n\n"
    return "" if before[-1].isspace() or text[0].isspace() else " "


def _key(sentence: str) -> str:
    return " ".join(sentence.split()).lower()


def _repeats(text: str) -> set[str]:
    return {_key(text[s:e]) for s, e in reader_spans(text) if len(text[s:e].split()) >= _REPEAT_WORDS}


class Draft:
    """One step's text while the model writes it: what is ready to be judged, and what has been shown of it.

    `before` is what the lawyer already reads of the run's reply (`state.reply`): the step goes on from it (`apart`:
    as a new paragraph), the checks judge the two together, and a long sentence of it said again is not shown twice.
    `reviewed` is a prefix of the step's text in the notation the checks and the reply keep.
    """

    def __init__(self, names: dict[int, str], source_ids: dict[str, str], live: bool, before: str = "",
                 apart: bool = False) -> None:
        self.names, self.source_ids = names, source_ids
        self.live = live
        self.before, self.apart = before, apart
        self.raw = ""
        self.shown = ""  # the visible part of the judged prefix of this step, shown
        self.repeats = _repeats(before)
        self._started = False  # the step's first piece carries the gap after `before`
        self._looked = 0.0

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
        """The reviewed prefix to judge now, or None: not live, too short to tell from narration, looked at less
        than PROBE_EVERY_S ago, or nothing new."""
        if not self.live or len(self.raw) < NARRATION_CHARS or time.monotonic() - self._looked < PROBE_EVERY_S:
            return None
        self._looked = time.monotonic()
        end = settled(self.raw)
        text = self.review(self.raw[:end]) if end else ""
        return text if len(self.visible(text)) > len(self.shown) else None

    def whole(self, reviewed: str) -> str:
        """The run's reply as the lawyer would read it with `reviewed` as this step's text: what the checks judge."""
        visible = self.visible(reviewed)
        return self.before + gap(self.before, visible, self.apart) + visible

    def fresh(self, reviewed: str) -> str:
        """What of `reviewed` the lawyer would read for the first time: what a check outweighed by the rest judges."""
        visible = self.visible(reviewed)
        return visible.removeprefix(self.shown)

    def take(self, reviewed: str) -> str | None:
        """What of `reviewed` (a judged prefix of the step's text) is new to the lawyer, "" when nothing is; None when
        the step's text no longer starts with what was shown, which the caller logs."""
        visible = self.visible(reviewed)
        if not visible.startswith(self.shown):
            return None
        piece = visible[len(self.shown):]
        if not piece.strip():
            return ""
        self.shown = visible
        if not self._started:
            self._started = True
            piece = gap(self.before, visible, self.apart) + piece
        return piece

    def restart(self) -> None:
        """Take the step's text from its start again, without showing twice a sentence already shown."""
        self.repeats |= _repeats(self.shown)
        self.shown = ""

    def visible(self, text: str) -> str:
        """The text without the long sentences the lawyer already reads, each taken whole with its list marker."""
        if not self.repeats:
            return text
        kept, last = [], 0
        for start, end in reader_spans(text):
            kept.append(text[last:start] if _key(text[start:end]) in self.repeats else text[last:end])
            last = end
        kept.append(text[last:])
        return "".join(kept)
