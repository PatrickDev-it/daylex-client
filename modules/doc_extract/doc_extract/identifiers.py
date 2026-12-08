"""Identifiers that carry their own check: an IBAN (ISO 13616, mod 97), Italy's codice fiscale and partita IVA. In
text an engine read, a single misread character turns one into another person's or another account's, and it reads
as plausibly as the right one. Each identifier has a shape (the places that hold a letter, those that hold a digit)
and a check character. A character the shape forbids where it stands is the engine's misreading of its look-alike (O
read as 0, I as 1, B as 8): `verify` puts the look-alike back only when the shape demands it and the check then holds,
and names every identifier whose check still fails, which `verified` makes an `uncertain` page. A check that fails
with a well-formed shape is never repaired by guessing: several one-character changes could satisfy it. An identifier
with a character lost, one too many or its start covered (a stamp over an IBAN's country) is named the same way. A
figure grouped by thousands has a shape too (`GROUPED_FIGURE`), and so has a date (`DATE`): one that breaks it is
named, never put back. So is a legal reference whose act, code or article suffix is one character off a known one
(`LEGAL_REFERENCE`: "D.Lys.", "2271-his"): the text cannot tell which known one was meant."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, replace

from .pages import OcrPage

__all__ = ["CODICE_FISCALE", "DATE", "GROUPED_FIGURE", "IBAN", "ITALIAN", "LEGAL_REFERENCE", "PARTITA_IVA",
           "Identifier", "Verified", "cf_check", "iban_valid", "piva_check", "verified", "verify"]

# The look-alikes an engine confuses, by what the place must hold.
_AS_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
_AS_DIGIT = {"O": "0", "D": "0", "Q": "0", "o": "0", "I": "1", "L": "1", "l": "1", "i": "1", "Z": "2", "S": "5",
             "G": "6", "B": "8"}
_LOWER_DIGITS = "ilo"  # the lower-case look-alikes of 1 and 0, read where an identifier holds digits
MAX_REPAIRS = 2  # look-alikes put back in one identifier: past this it is another kind of token, not a misreading

# IBAN lengths by country (ISO 13616 registry), for the countries whose accounts an Italian file names.
_IBAN_LENGTH = {"AD": 24, "AT": 20, "BE": 16, "BG": 22, "CH": 21, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "EE": 20,
                "ES": 24, "FI": 18, "FR": 27, "GB": 22, "GR": 27, "HR": 21, "HU": 28, "IE": 22, "IS": 26, "IT": 27,
                "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MC": 27, "MT": 31, "NL": 18, "NO": 15, "PL": 28, "PT": 25,
                "RO": 24, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "VA": 22}
# The shape of an Italian (and San Marino) IBAN: check digits, CIN letter, ABI and CAB digits, an account of either.
_IBAN_IT = "LLDDL" + "D" * 10 + "A" * 12
_IBAN_START = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(_IBAN_LENGTH) + r")(?= ?[0-9OIlSBio]{2})")
# An Italian IBAN's body (CIN letter, ABI and CAB, the account), looked for in runs of capitals and digits parted by
# single spaces: found where no IBAN was, a stamp or the edge took its country and check digits.
_IBAN_RUN = re.compile(r"[A-Z0-9]+(?: [A-Z0-9]+)*")
_BBAN_IT = re.compile(r"[A-Z][0-9]{10}[A-Z0-9]{12}")

# Codice fiscale: six letters, year, month letter, day, municipality letter and three digits, check letter. A digit
# place may hold its omocodia letter, which the Agenzia gives when two people would share a code.
_CF_SHAPE = "LLLLLLDDLDDLDDDL"
_OMOCODIA = "LMNPQRSTUV"
_MONTHS = "ABCDEHLMPRST"
_CF_ODD = dict(zip("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                   [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12,
                    14, 16, 10, 22, 25, 24, 23]))
_CF_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Z0-9]{16}(?![A-Za-z0-9])")
_CF_NEAR = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z0-9]{17}|[A-Z0-9]{15})(?![A-Za-z0-9])")  # a character lost or added
# Partita IVA: eleven digits, the last a check; looked for only after its label, since any eleven digits are not one.
_PIVA_TOKEN = re.compile(r"(?<![A-Za-z])(?i:partita\s+iva|p\.?\s?iva|c\.?\s?f\.?|codice\s+fiscale)[\s.:°n]{0,6}(?:IT ?)?"
                         r"([0-9OIlBSZ]{11})(?![A-Za-z0-9])")
# Thousands in groups of three after a dot or a comma, then the same mark and one or two digits: not a telephone
# number's next group.
_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?:(?:\.\d{3})+\.|(?:,\d{3})+,)\d{1,2}(?!\d|[.,]\d)")
# A date: day, month and year parted by a slash, a dot or a dash, the day and the month in four digits at most. A
# month of two digits at most keeps a figure grouped by thousands ("1.250.000") out.
_DATE = re.compile(r"(?<![\w/.,-])(\d{1,3})[/.-](\d{1,2})[/.-](\d{3,4})(?![\w/]|[.,-]\d)")

# Italian legal references, compared by their letters alone ("D.Lgs.", "D. Lgs." and "DLgs." are dlgs). A word one
# character off a target is a misreading of it; the other abbreviations an act or a code goes by are known as written,
# so that "Dir." or "D.P.G.R." is never taken for a misread "D.P.R.".
_ACTS = ("dlgs", "dlgt", "dpr", "dpcm")
_OTHER_ACTS = ("dl", "dm", "rd", "dd", "dr", "dlcps", "dpgr", "dpgp", "dpp", "dgr", "dcr", "dgp", "dir", "reg", "dec",
               "del", "det", "ord", "lr", "lp", "cost")
_CODES = ("cpc", "cpp", "cpa")
_OTHER_CODES = ("cds", "cpi", "cad", "cga", "cpv")
_SUFFIXES = ("bis", "ter", "quater", "quinquies", "sexies", "septies", "octies", "novies", "nonies", "decies",
             "undecies", "duodecies", "terdecies", "quaterdecies", "quinquiesdecies", "sexiesdecies", "septiesdecies",
             "octiesdecies")
# An act's abbreviation is the word before its number and year ("231/2002", "n. 231/2002") or its date and number:
# letters in groups parted by a dot and a space at most ("D. Lgs", "D.P.R."), never the "n." of the number.
_ACT = re.compile(r"(?<![\w.])((?:(?![nN]\.)[A-Za-z]{1,5}\.\s?){0,3}(?![nN]\.)[A-Za-z]{1,6}\.?)\s*"
                  r"(?=(?:n\.?\s*)?\d{1,5}\s*/\s*\d{2,4}\b|\d{1,2}\s+[a-z]+\s+\d{4}\s*,?\s*n\.)")
# An article and the ones listed with it, and the code written dotted right after them ("artt. 2271-bis e 2272 c.p.c.").
_ARTICLES = re.compile(r"(?i)\b(?:artt?\.|articol[oi])\s*\d{1,5}(?:-[a-z]+)?(?:\s*(?:,|e|ed)\s*\d{1,5}(?:-[a-z]+)?)*"
                       r"(?:\s*,?\s*([a-z]\.\s?[a-z]\.\s?[a-z]\.))?")
_SUFFIX = re.compile(r"\d-([A-Za-z]+)")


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
    seen = []
    for start in _IBAN_START.finditer(text):
        country, places, at = start[1], [], start.start()
        length = _IBAN_LENGTH[country]
        while at < len(text) and len(places) < length:  # its characters, in groups parted by single spaces
            if text[at].isalnum():
                if not (text[at].isdigit() or text[at].isupper() or text[at] in _LOWER_DIGITS):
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
        seen.append(range(places[0], places[-1] + 1))
        if len(places) < length or (at < len(text) and text[at].isalnum()):
            yield places, None  # an IBAN with characters missing or too many is read wrong
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars)).upper()
        yield places, ({i: fixed[i] for i in range(length) if fixed[i] != chars[i]} if iban_valid(fixed) else None)
    for run in _IBAN_RUN.finditer(text):  # an Italian body where no IBAN is: what stood before it is lost
        places = [run.start() + i for i, c in enumerate(run[0]) if c != " "]
        compact = "".join(text[i] for i in places)
        for body in _BBAN_IT.finditer(compact):
            lead = len(re.search(r"[0-9]{0,2}$", compact[:body.start()])[0])  # the check digits the stamp left
            where = places[body.start() - lead:body.end()]
            if not any(i in span for span in seen for i in where):
                yield where, None


def _codici_fiscali(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    for token in _CF_TOKEN.finditer(text):
        chars = token[0]
        repairs = _shaped(chars, _CF_SHAPE, _OMOCODIA)
        if repairs is None or sum(c.isalpha() for c in chars) < 6:  # not a codice fiscale: another code
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars))
        good = fixed[8] in _MONTHS and cf_check(fixed[:15]) == fixed[15]
        yield list(range(token.start(), token.end())), repairs if good else None
    for token in _CF_NEAR.finditer(text):  # no check can be made: only its shape, to the letter, names it
        chars = token[0]
        if len(chars) == 15:
            pairs = ((chars, _CF_SHAPE[:i] + _CF_SHAPE[i + 1:]) for i in range(16))
        else:
            pairs = ((chars[:i] + chars[i + 1:], _CF_SHAPE) for i in range(17))
        if sum(c.isdigit() for c in chars) >= 5 and any(_shaped(c, s, _OMOCODIA) == {} for c, s in pairs):
            yield list(range(token.start(), token.end())), None


def _partite_iva(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    for token in _PIVA_TOKEN.finditer(text):
        chars = token[1]
        repairs = _shaped(chars, "D" * 11)
        if repairs is None:
            continue
        fixed = "".join(repairs.get(i, c) for i, c in enumerate(chars))
        yield list(range(token.start(1), token.end(1))), repairs if piva_check(fixed[:10]) == fixed[10] else None


def _grouped_figures(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    """A figure grouped by thousands that ends in a group of one or two digits ("8.438.20", "513,532,59") is written
    in no locale: a decimal mark read as the other, or a digit lost. Which, the text cannot tell, so it is never put
    back."""
    for token in _GROUPED.finditer(text):
        yield list(range(token.start(), token.end())), None


def _dates(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    """A date with a day or a month no calendar has, or a year of three digits ("130/3/2025", "06/07/202"): a digit
    moved across the mark, or lost at a cell's edge. Which, the text cannot tell, so it is never put back."""
    for token in _DATE.finditer(text):
        day, month, year = token.groups()
        if len(day) + len(month) <= 4 and not (1 <= int(day) <= 31 and 1 <= int(month) <= 12 and len(year) == 4):
            yield list(range(token.start(), token.end())), None


def _one_off(word: str, targets: Sequence[str], known: Sequence[str]) -> bool:
    """Whether `word`, known as neither, is one character added, dropped or changed from one of `targets`."""
    if len(word) < 3 or word in targets or word in known:
        return False

    def near(target: str) -> bool:
        if abs(len(word) - len(target)) > 1:
            return False
        short, long = sorted((word, target), key=len)
        at = next((i for i, (a, b) in enumerate(zip(short, long)) if a != b), len(short))
        return short[at + (len(short) == len(long)):] == long[at + 1:]

    return any(near(target) for target in targets)


def _legal_references(text: str) -> Iterator[tuple[list[int], dict[int, str] | None]]:
    """An act, a code or an article suffix one character off a known one. Either of two known ones could be meant, and
    the letters, not the dots, are compared: so it is never put back."""
    for token in _ACT.finditer(text):
        if _one_off(re.sub(r"[^a-z]", "", token[1].lower()), _ACTS, _OTHER_ACTS):
            yield list(range(token.start(1), token.end(1))), None
    for articles in _ARTICLES.finditer(text):
        for suffix in _SUFFIX.finditer(articles[0]):
            if _one_off(suffix[1].lower(), _SUFFIXES, ()):
                start = articles.start() + suffix.start(1)
                yield list(range(start, start + len(suffix[1]))), None
        if articles[1] and _one_off(re.sub(r"[^a-z]", "", articles[1].lower()), _CODES, _OTHER_CODES):
            yield list(range(articles.start(1), articles.end(1))), None


IBAN = Identifier("iban", _ibans)
CODICE_FISCALE = Identifier("codice_fiscale", _codici_fiscali)
PARTITA_IVA = Identifier("partita_iva", _partite_iva)
GROUPED_FIGURE = Identifier("grouped_figure", _grouped_figures)
DATE = Identifier("date", _dates)
LEGAL_REFERENCE = Identifier("legal_reference", _legal_references)
ITALIAN = (IBAN, CODICE_FISCALE, PARTITA_IVA, GROUPED_FIGURE, DATE, LEGAL_REFERENCE)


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
