"""Check redundant Italian euro figures written in words beside a numeric amount."""

from __future__ import annotations

import re
from collections.abc import Iterator

from .amounts import italian_amount_spans, show_amount
from .rules import refusal

_UNITS = ("", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove")
_TEENS = ("dieci", "undici", "dodici", "tredici", "quattordici", "quindici", "sedici",
          "diciassette", "diciotto", "diciannove")
_TENS = ("", "", "venti", "trenta", "quaranta", "cinquanta", "sessanta", "settanta",
         "ottanta", "novanta")
_NUMBER_WORD = (r"(?:zero|uno|un|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|undici|"
                r"dodici|tredici|quattordici|quindici|sedici|diciassette|diciotto|diciannove|"
                r"vent|trent|quarant|cinquant|sessant|settant|ottant|novant|cent|mill|mila|milion)[a-zà-ù]*")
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


def _spelled(text: str) -> Iterator[tuple[int, re.Match[str], int]]:
    """Each euro figure with its words right after it: where the words' window starts in `text`, their match in
    the window, the figure in cents."""
    for _, end, cents in italian_amount_spans(text):
        window = text[end:end + 120]
        match = _WORDS.search(window)
        if match and not re.search(r"\d|€|[.!?](?=\s|$)", window[:match.start()]) and cents < 100_000_000_000:
            yield end, match, cents


def one_word(text: str) -> str:
    """`text` with the words of each figure under a million that spell it apart from the spacing written as one
    word, as Italian writes them («diciotto mila quattrocentocinquanta» → «diciottomilaquattrocentocinquanta»).
    Past a million "milione" is a noun and keeps its spaces; words that disagree are the check's."""
    out, last = [], 0
    for at, match, cents in _spelled(text):
        whole, start = cents // 100, at + match.start(1)
        if whole >= 1_000_000 or start < last or match[1] == italian_integer(whole) \
                or re.sub(r"\s+", "", match[1]).lower() != italian_integer(whole):
            continue
        out.append(text[last:start] + italian_integer(whole))
        last = at + match.end(1)
    return "".join(out) + text[last:]


def inconsistent_money_words(text: str) -> str | None:
    """Refuse an adjacent numeric/word euro pair only when it can be checked exactly."""
    for _, match, cents in _spelled(text):
        whole = cents // 100
        written = re.sub(r"\s+", "", match[1]).lower()
        cent_words = (match[2], match[3], match[4])
        if written == italian_integer(whole) and all(c is None or (0 if c.lower() == "zero" else int(c)) == cents % 100
                                                     for c in cent_words):
            continue
        return refusal(f"{show_amount(cents)} non coincide con l'importo in lettere «{match[1].strip()} euro»"
                       f". La forma corretta è «{italian_integer(whole)} euro e {cents % 100:02d}/100». "
                       "Usa questa forma o elimina le lettere, poi rimanda la chiamata.")
    return None
