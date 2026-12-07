"""Identifiers that carry their own check: an IBAN (ISO 13616, mod 97), Italy's codice fiscale and partita IVA. In
text an engine read, a single misread character turns one into another person's or another account's, and it reads
as plausibly as the right one. Each identifier has a shape (the places that hold a letter, those that hold a digit)
and a check character. A character the shape forbids where it stands is the engine's misreading of its look-alike (O
read as 0, I as 1, B as 8): `verify` puts the look-alike back only when the shape demands it and the check then holds,
and names every identifier whose check still fails, which `verified` makes an `uncertain` page. A check that fails
with a well-formed shape is never repaired by guessing: several one-character changes could satisfy it. A figure
grouped by thousands has a shape too (`GROUPED_FIGURE`): one that breaks it is named, never put back."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace

from .pages import OcrPage

__all__ = ["CODICE_FISCALE", "GROUPED_FIGURE", "IBAN", "ITALIAN", "PARTITA_IVA", "Identifier", "Verified", "cf_check",
           "iban_valid", "piva_check", "verified", "verify"]

# The look-alikes an engine confuses, by what the place must hold.
_AS_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
_AS_DIGIT = {"O": "0", "D": "0", "Q": "0", "I": "1", "L": "1", "l": "1", "Z": "2", "S": "5", "G": "6", "B": "8"}
MAX_REPAIRS = 2  # look-alikes put back in one identifier: past this it is another kind of token, not a misreading

# IBAN lengths by country (ISO 13616 registry), for the countries whose accounts an Italian file names.
_IBAN_LENGTH = {"AD": 24, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "EE": 20,
                "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27,
                "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25,
                "RO": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "VA": 22}
# The shape of an Italian (and San Marino) IBAN: check digits, CIN letter, ABI and CAB digits, an account of either.
_IBAN_IT = "LLDDL" + "D" * 10 + "A" * 12
_IBAN_START = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(_IBAN_LENGTH) + r")(?= ?[0-9OIlSB]{2})")

# Codice fiscale: six letters, year, month letter, day, municipality letter and three digits, check letter. A digit
# place may hold its omocodia letter, which the Agenzia gives when two people would share a code.
_CF_SHAPE = "LLLLLLDDLDDLDDDL"
_OMOCODIA = "LMNPQRSTUV"
_MONTHS = "ABCDEHLMPRST"
_CF_ODD = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12,
                    14, 16, 10, 22, 25, 24, 23]))
_CF_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{16}(?![A-Za-z0-9])")
# Partita IVA: eleven digits, the last a check; looked for only after its label, since any eleven digits are not one.
_PIVA_TOKEN = re.compile(r"(?<![A-Za-z])(?i:partita\s+iva|p\.?\s?iva|c\.?\s?f\.?|codice\s+fiscale)[\s.:°n]{0,6}(?:IT ?)?"
                         r"([0-9OIlBSZ]{11})(?![A-Za-z0-9])")
# Thousands in groups of three after a dot, then a dot and one or two digits: not a telephone number's next group.
_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+\.\d{1,2}(?!\d|[.,]\d)")


@dataclass(frozen=True)
class Identifier:
    """A kind of identifier: `find` gives, for each one in a text, the places of its characters and either the
    characters to put at some of them for its check to hold ({} when it holds as written), or None when it fails."""

    name: str
    find: Callable[[str], Iterator[tuple[list[int], dict[int, str] | None]]]


@dataclass(frozen=True)
class Verified:
    """A text with its identifiers checked: `fixed` as they read after their look-alikes were put back, `doubtful` as
    written when their check fails."""

    text: str
    fixed: tuple[str, ...] = ()
    doubtful: tuple[str, ...] = ()


def iban_valid(compact: str) -> bool:
    """Whether an IBAN without spaces passes ISO 13616's mod 97 check."""
    if not re.fullmatch(r"[A-Z]{2}[0-9]{2}[A-Z0-9]+", compact):
        return False
    moved = compact[4:] + compact[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


def cf_check(first: str) -> str:
    """The check letter of a codice fiscale's first fifteen characters."""
    total = sum(_CF_ODD[c] if i % 2 == 0 else int(c, 36) if c.isdigit() else ord(c) - ord("A")
                for i, c in enumerate(first))
    return chr(ord("A") + total % 26)


def piva_check(first: str) -> str:
    """The check digit of a partita IVA's first ten digits."""
    total = 0
    for i, c in enumerate(first):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return str((10 - total % 10) % 10)


def _shaped(chars: str, shape: str, digit_letters: str = "") -> dict[int, str] | None:
    """The look-alikes to put back for `chars` to have `shape` (L a letter, D a digit or one of `digit_letters`, A
    either), None when a character cannot be one the shape demands or too many would have to be put back."""
    repairs = {}
    for i, (c, want) in enumerate(zip(chars, shape)):
        if want == "L" and not c.isalpha():
            repairs[i] = _AS_LETTER.get(c, "")
        elif want == "D" and not c.isdigit() and c not in digit_letters:
            repairs[i] = _AS_DIGIT.get(c, "")
        elif want == "A" and c == "l":
            repairs[i] = "1"
    if "" in repairs.values() or len(repairs) > MAX_REPAIRS:
        return None
    return repairs


def _ibans(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    for start in _IBAN_START.finditer(text):
        country, places, at = start[1], [], start.start()
        length = _IBAN_LENGTH[country]
        while at < len(text) and len(places) < length:  # its characters, in groups parted by single spaces
            if text[at].isalnum():
                if not (text[at].isdigit() or text[at].isupper() or text[at] == "l"):
                    break  # a word in lower case: the text after the account
                places.append(at)
            elif not (text[at] == " " and places and text[at - 1] != " " and at + 1 < len(text)
                      and text[at + 1].isalnum()):
                break
            at += 1
        chars = "".join(text[i] for i in places)
        shape = _IBAN_IT if country in ("IT", "SM") else "LLDD" + "A" * (length - 4)
        repairs = _shaped(chars, shape[:len(chars)])
        if len(places) < length - MAX_REPAIRS or repairs is None:  # not an IBAN: a code and digits of another kind
            continue
        if len(places) < length or (at < len(text) and text[at].isalnum()):
            yield places, None  # an IBAN with characters missing or too many is read wrong
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars)).upper()
        yield places, ({i: fixed[i] for i in range(length) if fixed[i] != chars[i]} if iban_valid(fixed) else None)


def _codici_fiscali(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    for token in _CF_TOKEN.finditer(text):
        chars = token[0]
        repairs = _shaped(chars, _CF_SHAPE, _OMOCODIA)
        if repairs is None or sum(c.isalpha() for c in chars) < 6:  # not a codice fiscale: another code
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars))
        good = fixed[8] in _MONTHS and cf_check(fixed[:15]) == fixed[15]
        yield list(range(token.start(), token.end())), repairs if good else None


def _partite_iva(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    for token in _PIVA_TOKEN.finditer(text):
        chars = token[1]
        repairs = _shaped(chars, "D" * 11)
        if repairs is None:
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars))
        yield list(range(token.start(1), token.end(1))), repairs if piva_check(fixed[:10]) == fixed[10] else None


def _grouped_figures(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    """A figure grouped by thousands that ends in a group of one or two digits ("8.438.20") is written in no locale: a
    decimal comma read as a dot, or a digit lost. Which, the text cannot tell, so it is never put back."""
    for token in _GROUPED.finditer(text):
        yield list(range(token.start(), token.end())), None


IBAN = Identifier("iban", _ibans)
CODICE_FISCALE = Identifier("codice_fiscale", _codici_fiscali)
PARTITA_IVA = Identifier("partita_iva", _partite_iva)
GROUPED_FIGURE = Identifier("grouped_figure", _grouped_figures)
ITALIAN = (IBAN, CODICE_FISCALE, PARTITA_IVA, GROUPED_FIGURE)


def verify(text: str, identifiers: Sequence[Identifier] = ITALIAN) -> Verified:
    """`text` with each identifier's look-alikes put back where its shape demands them and its check then holds."""
    chars, fixed, doubtful = list(text), [], []
    for kind in identifiers:
        for places, repairs in kind.find(text):
            if repairs is None:
                doubtful.append("".join(text[i] for i in places))
            elif repairs:
                for i, c in repairs.items():
                    chars[places[i]] = c
                fixed.append("".join(chars[i] for i in places))
    return Verified("".join(chars), tuple(fixed), tuple(doubtful))


def verified(page: OcrPage, identifiers: Sequence[Identifier] = ITALIAN) -> OcrPage:
    """An engine's page with its identifiers verified: one whose check fails makes a page read whole `uncertain`, with
    the reason `unverified_identifier`, so the reader is told to look at the original."""
    if page.status not in ("read", "uncertain") or not page.text:
        return page
    checked = verify(page.text, identifiers)
    if checked.doubtful and page.status == "read":
        return replace(page, text=checked.text, status="uncertain", reason="unverified_identifier")
    return replace(page, text=checked.text)
