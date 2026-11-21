"""Numbers the law sets, written once. The guides write them into the prompts, the checks compute with them and
the deadlines count on them: when a rate or a term changes, this is the one line to change."""

from __future__ import annotations

CPA_RATE = 0.04
IVA_RATE = 0.22
SPESE_GENERALI_RATE = 0.15

MAX_MENSILITA = 36

OPPOSIZIONE_DI_GIORNI = 40
OPPOSIZIONE_DI_MIN_GIORNI = 10
OPPOSIZIONE_DI_MAX_GIORNI = 60


def percent(rate: float) -> str:
    """0.04 -> "4", the number alone (for a pattern that looks for it in a text)."""
    return f"{rate * 100:g}"


def pct(rate: float) -> str:
    """0.04 -> "4%", as the guides write a rate."""
    return f"{percent(rate)}%"
