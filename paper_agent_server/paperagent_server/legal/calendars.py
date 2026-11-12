"""Versioned date arithmetic. Selecting the applicable legal regime remains explicit."""
from datetime import date, timedelta


def _easter(year: int) -> date:
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month, day = divmod(h + ell - 7 * m + 114, 31)
    return date(year, month, day + 1)


_FIXED_HOLIDAYS = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (11, 1), (12, 8), (12, 25), (12, 26)}


def _holiday(day: date) -> bool:
    return (day.month, day.day) in _FIXED_HOLIDAYS or (day.year >= 2026 and (day.month, day.day) == (10, 4)) or day == _easter(day.year) + timedelta(days=1)


def ferial_label(year: int) -> str:
    return "1 agosto-15 settembre" if year < 2015 else "1-31 agosto"


def ferial(day: date) -> bool:
    # D.L.132/2014 art.16(3): the reduced period applies from 2015, not on textual amendment day.
    return day.month == 8 or (day.year < 2015 and day.month == 9 and day.day <= 15)


def civil_days(start: date, days: int, *, suspended: bool) -> tuple[date, dict]:
    if start < date(2009, 7, 4):
        raise ValueError("calendario anteriore al 04/07/2009: regime del sabato da qualificare")
    if type(days) is not int or not 1 <= days <= 3660 or start.year > 9990:
        raise ValueError("termine fuori dai limiti di calcolo")
    current, counted, skipped = start, 0, 0
    while counted < days:
        current += timedelta(days=1)
        if suspended and ferial(current):
            skipped += 1
        else:
            counted += 1
    unadjusted = current
    while current.weekday() >= 5 or _holiday(current):
        current += timedelta(days=1)
    return current, {"policy": "civil_it_forward_days_v2", "start_excluded": True,
                     "ferial": suspended, "suspended_days": skipped, "unadjusted": unadjusted.isoformat(),
                     "roll_days": (current - unadjusted).days,
                     "sources": ["art. 155 c.p.c.", "artt. 1 e 3 L. 742/1969", "art. 16, c.3 D.L. 132/2014",
                                 "art. 58 L. 69/2009", "L. 260/1949", "L. 151/2025"],
                     "limitations": "solo giorni in avanti; sospensioni straordinarie ed eccezioni da verificare"}

