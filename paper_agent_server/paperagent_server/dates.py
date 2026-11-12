"""Dates as Italian legal text writes them - "03/09/2026", "3/9/2026", "3 settembre 2026", "1° marzo 2026" -
found, compared and written one way, as `datetime.date`. The checks, the deadlines, the case-file cards and the
analysis all read a date through here: a date one of them can read and another cannot is a fact checked in one
place and invented in the other."""

from __future__ import annotations

import re
from datetime import date

MONTHS = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre",
          "novembre", "dicembre")
# For patterns elsewhere that name a month ("marzo 2024", "nel mese di luglio").
MONTH_NAMES = "|".join(MONTHS)
_MONTH_NUMBER = {m: i for i, m in enumerate(MONTHS, 1)}

# The day, then "/month/year" (groups 2-3) or the month's name and the year (groups 4-5).
DATE = re.compile(rf"(?<!\d)(\d{{1,2}})(?:/(\d{{1,2}})/(\d{{4}})|°?\s+({MONTH_NAMES})\s+(\d{{4}}))(?!\d)",
                  re.IGNORECASE)


def parse_date(m: re.Match[str]) -> date | None:
    """The date a DATE match writes; None when there is no such day (31/02/2026, 12/13/2026)."""
    try:
        if m[2]:
            return date(int(m[3]), int(m[2]), int(m[1]))
        return date(int(m[5]), _MONTH_NUMBER[m[4].lower()], int(m[1]))
    except ValueError:
        return None


def dates_in(text: str) -> set[date]:
    """Every real date in the text, however it is written."""
    return {d for m in DATE.finditer(text) if (d := parse_date(m)) is not None}


def date_pattern(day: date) -> str:
    """A regex for this date, in figures (with or without leading zeros) or in words; match it ignoring case."""
    d, m, y = day.day, day.month, day.year
    return rf"(?<!\d)0?{d}/0?{m}/{y}(?!\d)|(?<!\d)0?{d}°?\s+{MONTHS[m - 1]}\s+{y}(?!\d)"


def has_date(text: str, day: date) -> bool:
    """Whether the text writes this date, in figures (with or without leading zeros) or in words."""
    return re.search(date_pattern(day), text, re.IGNORECASE) is not None


def show_date(day: date) -> str:
    """The date as the documents write it: 03/09/2026."""
    return f"{day:%d/%m/%Y}"
