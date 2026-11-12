"""Italian only: what the server checks at runtime against the other languages.

The logit bias that keeps the model out of them is built once per model by language_bias.py; this module loads it
and is the last line of defence after it: a reply in another script, or in English, is not Italian.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .lexicon import ENGLISH_MARKERS, ITALIAN_MARKERS

# UTF-8 lead bytes of the scripts to ban (bytes >= 0xC0 only ever start a character).
# Allowed: C0-CF (accented Latin - foreign client names keep their letters - and Greek),
# E2 (punctuation, €, arrows), EE-EF. E1 goes too: with English pushed down the model
# otherwise drifts into Vietnamese ("của", "lớn"), which lives there.
_FOREIGN_LEADS = frozenset([*range(0xD0, 0xE0), 0xE0, 0xE1, *range(0xE3, 0xEE), *range(0xF0, 0xF5)])
# Fullwidth forms (U+FF00-FFEF) and CJK punctuation spelled with EF: "，" "：" "（".
_FULLWIDTH = (0xFF00, 0xFFEF)
# Vietnamese letters outside E1 (no Italian or European name uses them).
_VIETNAMESE = frozenset("ơưƠƯ")


def foreign(raw: bytes) -> bool:
    if any(b in _FOREIGN_LEADS for b in raw):
        return True
    text = raw.decode("utf-8", "ignore")
    return any(_FULLWIDTH[0] <= ord(ch) <= _FULLWIDTH[1] or ch in _VIETNAMESE for ch in text)


# What a reply quotes: someone else's words, in their language («...», “...”, "..." within a line).
_QUOTED = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')


def unquoted(text: str) -> str:
    """The text without what it quotes: the words that are its own."""
    return _QUOTED.sub(" ", text)


def not_italian(text: str) -> bool:
    """A reply written in another language (the last line of defence after the bias)."""
    if any(foreign(ch.encode()) for ch in text if ord(ch) > 0x7F):
        return True
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ']+", text)]
    english_words = sum(w in ENGLISH_MARKERS for w in words)
    italian_words = sum(w in ITALIAN_MARKERS for w in words)
    return english_words >= 4 and english_words > 2 * italian_words


def load(path: str) -> list[list[float]]:
    """The [[token_id, bias], ...] list for llama-server, or [] when it was never built."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["bias"]
    except (OSError, ValueError, KeyError):
        return []
