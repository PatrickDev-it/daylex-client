"""Dates as Italian legal text writes them - "03/09/2026", "3/9/2026", "3 settembre 2026", "1° marzo 2026" -
found, compared and written one way, as `datetime.date`. The checks, the deadlines, the case-file cards and the
analysis all read a date through here: a date one of them can read and another cannot is a fact checked in one
place and invented in the other. What a text states also counts the data pasted into it ("as_of": "2020-01-01");
DATE stays the spans of the written forms, the ones a document is judged and corrected on."""

from __future__ import annotations

import re
from datetime import date

MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
          "novembre", "dicembre")
MONTH_NAMES = "|".join(MONTHS)
_MONTH_NUMBER = {m: i for i, m in enumerate(MONTHS, 1)}

DATE = re.compile(rf"(?<!\d)(\d{{1,2}})(?:/(\d{{1,2}})/(\d{{4}})|°?\s+({MONTH_NAMES})\s+(\d{{4}}))(?!\d)",
                  re.IGNORECASE)
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")


def parse_date(m: re.Match[str]) -> date | None:
    """The date a DATE match writes; None when there is no such day (31/02/2026, 12/13/2026)."""
    try:
        if m[2]:
            return date(int(m[3]), int(m[2]), int(m[1]))
        return date(int(m[5]), _MONTH_NUMBER[m[4].lower()], int(m[1]))
    except ValueError:
        return None


def _iso_date(m: re.Match[str]) -> date | None:
    try:
        return date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def dates_in(text: str) -> set[date]:
    """Every real date in the text, however it is written."""
    return ({d for m in DATE.finditer(text) if (d := parse_date(m)) is not None}
            | {d for m in _ISO.finditer(text) if (d := _iso_date(m)) is not None})


def date_pattern(day: date) -> str:
    """A regex for this date, in figures (with or without leading zeros), in words or as data (2026-09-03); match
    it ignoring case."""
    d, m, y = day.day, day.month, day.year
    return (rf"(?<!\d)0?{d}/0?{m}/{y}(?!\d)|(?<!\d)0?{d}°?\s+{MONTHS[m - 1]}\s+{y}(?!\d)"
            rf"|(?<!\d){y}-{m:02d}-{d:02d}(?!\d)")


def has_date(text: str, day: date) -> bool:
    """Whether the text writes this date, in figures (with or without leading zeros) or in words."""
    return re.search(date_pattern(day), text, re.IGNORECASE) is not None


def show_date(day: date) -> str:
    """The date as the documents write it: 03/09/2026."""
    return f"{day:%d/%m/%Y}"


def spelled(text: str, day: date) -> str:
    """The date as `text` writes it ("7 ottobre 2026"), or as the documents write it when `text` has it otherwise."""
    return next((m[0] for m in DATE.finditer(text) if parse_date(m) == day), show_date(day))
