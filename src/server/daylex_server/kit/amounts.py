"""Euro amounts as the studio writes them - "18.450,00 €", "€ 1.029,60", "3000 euro", "euro 518" as the law
writes them, and "8,200 EUR" in a
request written in English - found, compared and written one way. An amount is an int of cents: 1.029,60 € is
102960. The checks, the case-file cards, the precedents and the guides' reviews all read an amount through here."""

from __future__ import annotations

import re
from collections.abc import Iterable

from .constants import CPA_RATE, IVA_RATE, MAX_MENSILITA, SPESE_GENERALI_RATE

_END = r"(?![.,]?\d)"
_IT = re.compile(r"(?<![\d.,/])(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?\s*(?:€|euro|EUR)"
                 rf"|(?:€|EUR|\b[Ee]uro)\s*(\d{{1,3}}(?:\.\d{{3}})+|\d+)(?:,(\d{{2}}))?{_END}")
_EN = re.compile(r"(?<![\d.,/])(\d{1,3}(?:,\d{3})+)(?:\.(\d{2}))?\s*(?:€|euro|EUR)"
                 rf"|(?:€|EUR)\s*(\d{{1,3}}(?:,\d{{3}})+)(?:\.(\d{{2}}))?{_END}")


def _cents(m: re.Match[str], thousands: str) -> int:
    whole, cents = (m[1], m[2]) if m[1] else (m[3], m[4])
    return int(whole.replace(thousands, "")) * 100 + int(cents or 0)


def amounts_in(text: str) -> set[int]:
    """Every euro amount in the text, in cents."""
    return {_cents(m, ".") for m in _IT.finditer(text)} | {_cents(m, ",") for m in _EN.finditer(text)}


_FIGURE = re.compile(r"(?<![\d.,/])(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(?![\d]|[.,]\d)")


def figures_in(text: str) -> set[int]:
    """Every amount a source states, in cents: those written with their currency, and every figure with two decimals
    ("8.438,20" under a column headed "Importo €"). A whole number without its currency is no amount: an article,
    a docket, a year. For what a source states, never for what a claim asserts, which writes its currency."""
    return amounts_in(text) | {int(m[1].replace(".", "")) * 100 + int(m[2]) for m in _FIGURE.finditer(text)}


def amount_spans(text: str) -> list[tuple[int, int, int]]:
    """Euro amounts with their offsets, in both supported number formats, without overlapping duplicates."""
    found = [(m.start(), m.end(), _cents(m, mark)) for pattern, mark in ((_IT, "."), (_EN, ","))
             for m in pattern.finditer(text)]
    chosen: list[tuple[int, int, int]] = []
    for item in sorted(found, key=lambda x: (x[0], -(x[1] - x[0]))):
        if not chosen or item[0] >= chosen[-1][1]:
            chosen.append(item)
    return chosen


def italian_amount_spans(text: str) -> list[tuple[int, int, int]]:
    """Italian euro figures with their source span and value in cents."""
    return [(m.start(), m.end(), _cents(m, ".")) for m in _IT.finditer(text)]


def amount_after(lead: str, text: str) -> int | None:
    """The amount written right after `lead`, a pattern with no capturing group: `amount_after(r"acconto\\D{0,20}?",
    "acconto di 1.000 €")` is 100000. None when the text has no such amount."""
    m = re.search(f"{lead}(?:{_IT.pattern})", text, re.IGNORECASE)
    return _cents(m, ".") if m else None


def whole_pattern(cents: int) -> str:
    """The regex source for the whole part as a document writes it, with or without thousands dots."""
    return r"\.?".join(f"{cents // 100:,}".split(","))


def has_amount(text: str, cents: int) -> bool:
    """Whether the text writes this amount: "18.450", "18450", "18.450,00" for 1845000; "1.029,60" for 102960."""
    rest = cents % 100
    tail = rf",{rest:02d}" if rest else r"(?:,00)?"
    return re.search(rf"(?<![\d.,]){whole_pattern(cents)}{tail}(?![\d])", text) is not None


def show_amount(cents: int) -> str:
    """The amount as the documents write it: 1.029,60 €."""
    whole, rest = divmod(cents, 100)
    return f"{whole:,}".replace(",", ".") + f",{rest:02d} €"


def near_any(cents: int, values: Iterable[int]) -> bool:
    """Whether the amount is one of the values, give or take the cent a rounding moves."""
    return any(abs(cents - v) <= 1 for v in values)


_BASE_AMOUNTS = 12


def _base_amounts(given: set[int] | frozenset[int]) -> list[int]:
    ordered = sorted(given)
    return ordered if len(ordered) <= _BASE_AMOUNTS else ordered[:_BASE_AMOUNTS // 2] + ordered[-(_BASE_AMOUNTS // 2):]


def arithmetic_totals(given: set[int] | frozenset[int]) -> set[int]:
    """Bounded additions/subtractions only: no inferred tax rate or statutory multiplier."""
    base = _base_amounts(given)
    values = {sum(base)} if base else set()
    for i, a in enumerate(base):
        for b in base[i + 1:]:
            values |= {a + b, abs(a - b)}
    return values


# A multiplier the law attaches to a figure, with the words a sentence names it by: the double of a caparra that the
# party who gave it may claim back (art. 1385 c.c.).
_NAMED_MULTIPLES = ((re.compile(r"(?i)\bdoppio\b[^.;]{0,60}\bcaparr|\bcaparr\w*[^.;]{0,60}\bdoppio\b"), 2),)


def named_multiples(text: str, given: set[int] | frozenset[int]) -> set[int]:
    """The amounts a sentence computes by a statutory multiplier it names ("il doppio della caparra"), never one
    the reader is left to infer: arithmetic_totals stays additions and subtractions only."""
    base = _base_amounts(given)
    return {k * a for pattern, k in _NAMED_MULTIPLES if pattern.search(text) for a in base}


# A product written with its operation, either way round: «5.400,00 € (3 × 1.800,00 €)», «1.800,00 € × 3». The
# multiplicand may drop the currency the product beside it carries.
_TIMES = r"\s*[×x*]\s*"
_OPERAND = r"(?:(?:€|EUR|\b[Ee]uro)\s*)?(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?(?:\s*(?:€|euro|EUR))?"
_SHOWN_PRODUCT = re.compile(rf"(?<![\d.,/])(?:(\d{{1,2}}){_TIMES}{_OPERAND}|{_OPERAND}{_TIMES}(\d{{1,2}})){_END}")


def shown_products(text: str, given: set[int] | frozenset[int]) -> set[int]:
    """The amounts a sentence computes by a multiplication it writes out, of a given amount: the reader checks the
    operation it shows, as with the sum of the amounts a sentence states. A count it leaves to infer («tre canoni»)
    shows none."""
    found = set()
    for m in _SHOWN_PRODUCT.finditer(text):
        times, whole, cents = (m[1], m[2], m[3]) if m[1] else (m[6], m[4], m[5])
        amount = int(whole.replace(".", "")) * 100 + int(cents or 0)
        if int(times) > 1 and near_any(amount, given):
            found.add(int(times) * amount)
    return found


def derivable(given: set[int]) -> set[int]:
    """Amounts (in cents) a user computes from the given ones: sums, differences, CPA and IVA, the double or half
    of a caparra (art. 1385 c.c.) and a monthly figure times months (canoni arretrati, mensilità)."""
    base = _base_amounts(given)
    values = {0} | given | arithmetic_totals(given) | {a // 2 for a in base}
    values |= {k * a for a in base for k in range(2, MAX_MENSILITA + 1)}
    for v in list(values):
        cpa = round(v * CPA_RATE)
        iva = round((v + cpa) * IVA_RATE)
        values |= {cpa, v + cpa, iva, v + cpa + iva, round(v * IVA_RATE), round(v * (1 + IVA_RATE)),
                   round(v * SPESE_GENERALI_RATE)}
    return values
