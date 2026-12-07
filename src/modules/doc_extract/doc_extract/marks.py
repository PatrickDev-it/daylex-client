"""How every reader writes the marks a file shows but does not hold as text. A footnote mark or an exponent is set
raised: its digits are Unicode superscripts, so "42.956,56" with its note 1 reads 42.956,56¹ and never 42.956,561,
and "m2" set raised reads m². A list number (1., a), IV.) is counted by the word processor: `counter` writes it."""

from __future__ import annotations

__all__ = ["counter", "superscript"]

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
