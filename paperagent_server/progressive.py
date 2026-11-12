"""The reply shown while the model writes it, a verified sentence at a time (rfc/040).

The model's text of a step grows in `Draft`. Up to its last finished sentence - never inside a citation, a link, a
quotation or a bold run still open - it is `settled`: that prefix, in the notation the checks read, is what the
second passes judge (hooks.probe) and, when they pass, what is shown. What is shown is never taken back, so nothing
reaches the lawyer that the checks have not passed; the whole reply still passes them once more at the end.
"""

from __future__ import annotations

import time

from .references import evidence_notation, resolve_keys
from .textmatch import sentence_spans

# Below this the text of a step may be the line before a tool call ("Cerco le norme."): it stays private.
NARRATION_CHARS = 280
# The checks read the whole prefix again each time: at most this often while the model writes.
PROBE_EVERY_S = 1.0
_PAIRS = (("[", "]"), ("(", ")"), ("«", "»"), ("“", "”"))


def _open(text: str) -> bool:
    """A citation, a link, a quotation, a bold run or a code block that this text starts and does not close."""
    return (any(text.count(a) > text.count(b) for a, b in _PAIRS) or text.count("**") % 2 == 1
            or text.count("```") % 2 == 1 or text.count('"') % 2 == 1)


def settled(text: str) -> int:
    """How much of a text still being written can be judged: up to the end of a finished sentence (the last one may
    still grow), and never inside something open. 0 when nothing can."""
    ends = [end for _, end in sentence_spans(text)[:-1]]
    for end in reversed(ends):
        if not _open(text[:end]):
            return end
    return 0


def _key(sentence: str) -> str:
    return " ".join(sentence.split()).lower()


class Draft:
    """One step's text while the model writes it: what is ready to be judged, and what has been shown of it.

    `reviewed` is a prefix of the step's text in the notation the checks and the reply keep (`state.reply`);
    `prior` is the text already shown of the answer this step repairs, whose sentences are not shown twice.
    """

    def __init__(self, names: dict[int, str], source_ids: dict[str, str], live: bool, prior: str = "") -> None:
        self.names, self.source_ids = names, source_ids
        self.live = live
        self.raw = ""
        self.shown = ""  # the judged prefix of the reviewed text, shown (or skipped as already shown)
        self.repeats = {_key(s) for s in _sentences(prior)}
        self._probed = 0.0

    def review(self, text: str) -> str:
        """The text as the checks and the run's reply read it."""
        return resolve_keys(evidence_notation(text, self.source_ids), self.names)

    def add(self, delta: str) -> None:
        self.raw += delta

    def stop(self) -> None:
        """A tool call is coming: what the step writes from here is narration, and stays private."""
        self.live = False

    def ready(self) -> str | None:
        """The reviewed prefix to judge now, or None: not live, too short to tell from narration, nothing new, or
        judged less than PROBE_EVERY_S ago."""
        if not self.live or len(self.raw) < NARRATION_CHARS or time.monotonic() - self._probed < PROBE_EVERY_S:
            return None
        end = settled(self.raw)
        text = self.review(self.raw[:end]) if end else ""
        if len(text) <= len(self.shown):
            return None
        self._probed = time.monotonic()
        return text

    def take(self, reviewed: str) -> str | None:
        """What of `reviewed` (a judged prefix of the step's text) is new to the lawyer; None when the step's text no
        longer starts with what was shown, which the caller logs and shows nothing for."""
        if not reviewed.startswith(self.shown):
            return None
        piece, self.shown = reviewed[len(self.shown):], reviewed
        if not self.repeats:
            return piece
        # A repair goes on after the text shown: the sentences it says again are not shown twice.
        kept, last = [], 0
        for start, end in sentence_spans(piece):
            if _key(piece[start:end]) in self.repeats:
                kept.append(piece[last:start])
            else:
                kept.append(piece[last:end])
            last = end
        kept.append(piece[last:])
        return "".join(kept)

    def restart(self) -> None:
        """Take the step's text from its start again, without showing twice a sentence already shown."""
        self.repeats |= {_key(s) for s in _sentences(self.shown)}
        self.shown = ""


def _sentences(text: str) -> list[str]:
    return [text[s:e] for s, e in sentence_spans(text)]
