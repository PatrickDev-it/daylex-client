"""How every reader writes the marks a file shows but does not hold as text. A footnote mark or an exponent is set
raised: its digits are Unicode superscripts, so "42.956,56" with its note 1 reads 42.956,56¹ and never 42.956,561,
and "m2" set raised reads m². A list number (1., a), IV.) is counted by the word processor: `counter` writes it.
Text the file holds and its author hid reads between the locale's hidden marks, "[hidden: ...]" (`hidden`); what a
page repeats (a header, a footer) or a diagram holds stands under a marker line of its own (`heading`). Every format
writes them through here: a reader with its own wording would show one format's hidden text unmarked, as if it were
what a person was shown."""

from __future__ import annotations

from .locales import Locale

__all__ = ["counter", "heading", "hidden", "hidden_bounds", "superscript"]

_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_ROMAN = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"),
          (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def superscript(text: str) -> str:
    """`text` set raised: its digits as superscripts; any other character, which Unicode may not raise, as it is."""
    return text.translate(_SUPERSCRIPT)


def _roman(n: int) -> str:
    out = ""
    for value, digits in _ROMAN:
        out += digits * (n // value)
        n %= value
    return out


def counter(n: int, kind: str) -> str:
    """List number `n` in format `kind`, Word's names: decimal, decimalZero (01), lowerLetter and upperLetter (a, b...
    z, aa, bb), lowerRoman and upperRoman; any other format, one of words, in digits."""
    if kind in ("upperLetter", "lowerLetter") and n > 0:
        letters = chr(ord("A") + (n - 1) % 26) * ((n - 1) // 26 + 1)
        return letters if kind == "upperLetter" else letters.lower()
    if kind in ("upperRoman", "lowerRoman") and 0 < n < 4000:
        return _roman(n) if kind == "upperRoman" else _roman(n).lower()
    return f"{n:02d}" if kind == "decimalZero" and 0 <= n < 10 else str(n)


def hidden_bounds(loc: Locale) -> tuple[str, str]:
    """What is written before and after a stretch of hidden text: ("[hidden: ", "]") in English."""
    return f"[{loc.say('hidden')}: ", "]"


def hidden(text: str, loc: Locale) -> str:
    """`text` between the hidden marks, each of its lines apart (a line read alone still shows it is hidden), the
    spaces around a line left outside; a line of spaces alone is not hidden text."""
    before, after = hidden_bounds(loc)

    def mark(line: str) -> str:
        core = line.strip()
        if not core:
            return line
        return line[:len(line) - len(line.lstrip())] + before + core + after + line[len(line.rstrip()):]

    return "\n".join(mark(line) for line in text.split("\n"))


def heading(loc: Locale, key: str) -> str:
    """The marker line `key` names ("Header", "Footer", "Diagram"): "[Header]"."""
    return f"[{loc.say(key)}]"
