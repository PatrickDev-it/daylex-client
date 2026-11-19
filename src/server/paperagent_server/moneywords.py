"""Check redundant Italian euro figures written in words beside a numeric amount."""

from __future__ import annotations

import re

from .amounts import italian_amount_spans, show_amount
from .rules import refusal

_UNITS = ("", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove")
_TEENS = ("dieci", "undici", "dodici", "tredici", "quattordici", "quindici", "sedici",
          "diciassette", "diciotto", "diciannove")
_TENS = ("", "", "venti", "trenta", "quaranta", "cinquanta", "sessanta", "settanta",
         "ottanta", "novanta")
_NUMBER_WORD = (r"(?:zero|uno|un|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|"
                r"dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|diciannove|"
                r"vent|trent|quarant|cinquant|sessant|settant|ottant|novant|cent|mill)[a-zà-ù]*")
_WORDS = re.compile(r"\b(" + _NUMBER_WORD + r"(?:\s+" + _NUMBER_WORD + r")*)"
                    r"(?:/(\d{2})(?:\s+euro)?|\s+euro(?:/(\d{2})|\s+e\s+(\d{2}|zero)/100)?)"
                    r"(?!/\d{2}|\s+e\s+\w+/100)",
                    re.IGNORECASE)


def _under_thousand(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    prefix = ("cent" if 80 <= rest <= 89 else "cento") if hundreds else ""
    if hundreds > 1:
        prefix = _UNITS[hundreds] + prefix
    if rest < 10:
        return prefix + _UNITS[rest]
    if rest < 20:
        return prefix + _TEENS[rest - 10]
    tens, units = divmod(rest, 10)
    word = _TENS[tens]
    if units in (1, 8):
        word = word[:-1]
    return prefix + word + _UNITS[units]


def italian_integer(n: int) -> str:
    """Canonical spelling for nonnegative integer euro amounts below one billion."""
    if not 0 <= n < 1_000_000_000:
        raise ValueError("amount out of supported range")
    if n == 0:
        return "zero"
    millions, remainder = divmod(n, 1_000_000)
    thousands, units = divmod(remainder, 1_000)
    return (("unmilione" if millions == 1 else _under_thousand(millions) + "milioni") if millions else "") + \
        (("mille" if thousands == 1 else _under_thousand(thousands) + "mila") if thousands else "") + \
        _under_thousand(units)


def inconsistent_money_words(text: str) -> str | None:
    """Refuse an adjacent numeric/word euro pair only when it can be checked exactly."""
    for _, end, cents in italian_amount_spans(text):
        window = text[end:end + 120]
        match = _WORDS.search(window)
        if not match:
            continue
        before = window[:match.start()]
        if re.search(r"\d|€|[.!?](?=\s|$)", before):
            continue  # a different amount or sentence intervenes
        whole = cents // 100
        if whole >= 1_000_000_000:
            continue
        written = re.sub(r"\s+", "", match[1]).lower()
        cent_words = (match[2], match[3], match[4])
        if written == italian_integer(whole) and all(c is None or (0 if c.lower() == "zero" else int(c)) == cents % 100
                                                     for c in cent_words):
            continue
        return refusal(f"{show_amount(cents)} non coincide con l'importo in lettere «{match[1].strip()} euro»"
                       f". La forma corretta è «{italian_integer(whole)} euro e {cents % 100:02d}/100». "
                       "Usa questa forma o elimina le lettere, poi rimanda la chiamata.")
    return None
