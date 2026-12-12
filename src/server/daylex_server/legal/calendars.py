"""Versioned date arithmetic. Selecting the applicable legal regime remains explicit."""
import calendar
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
    return day.month == 8 or (day.year < 2015 and day.month == 9 and day.day <= 15)


_SATURDAY_RULE = date(2009, 7, 4)


def calendar_months(start: date, months: int) -> date:
    """The same day of the month `months` later, by the calendar (art. 155, secondo comma, c.p.c.); the month's last
    day where it has no such day."""
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    return date(year, month + 1, min(start.day, calendar.monthrange(year, month + 1)[1]))


def civil_days(start: date, days: int, *, suspended: bool, back: bool = False) -> tuple[date, dict]:
    """The day a term of `days` days from `start` ends: `start` is not counted, and an end on a Saturday, a Sunday or
    a holiday moves to the next working day. `back` counts the term backwards («settanta giorni prima dell'udienza»)
    and moves such an end to the working day before, so that the whole term stays free."""
    if start < _SATURDAY_RULE:
        raise ValueError("calendario anteriore al 04/07/2009: regime del sabato da qualificare")
    if type(days) is not int or not 1 <= days <= 3660 or start.year > 9990:
        raise ValueError("termine fuori dai limiti di calcolo")
    step = timedelta(days=-1 if back else 1)
    current, counted, skipped = start, 0, 0
    while counted < days:
        current += step
        if suspended and ferial(current):
            skipped += 1
        else:
            counted += 1
    unadjusted = current
    while current.weekday() >= 5 or _holiday(current):
        current += step
    if current < _SATURDAY_RULE:
        raise ValueError("calendario anteriore al 04/07/2009: regime del sabato da qualificare")
    return current, {"policy": "civil_it_backward_days_v1" if back else "civil_it_forward_days_v2",
                     "start_excluded": True,
                     "ferial": suspended, "suspended_days": skipped, "unadjusted": unadjusted.isoformat(),
                     "roll_days": abs((current - unadjusted).days),
                     "sources": ["art. 155 c.p.c.", "artt. 1 e 3 L. 742/1969", "art. 16, c.3 D.L. 132/2014",
                                 "art. 58 L. 69/2009", "L. 260/1949", "L. 151/2025"],
                     "limitations": ("termine a ritroso, anticipato al giorno non festivo precedente; " if back else
                                     "solo giorni in avanti; ") + "sospensioni straordinarie ed eccezioni da verificare"}

