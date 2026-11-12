"""Numbers the law sets, written once. The guides write them into the prompts, the checks compute with them and
the deadlines count on them: when a rate or a term changes, this is the one line to change."""

from __future__ import annotations

# Cassa Forense: the contributo integrativo on a lawyer's fee (art. 11 L. 576/1980).
CPA_RATE = 0.04
# IVA, aliquota ordinaria, on fee + CPA (art. 16 D.P.R. 633/1972).
IVA_RATE = 0.22
# Rimborso forfettario delle spese generali (art. 2 D.M. 55/2014), only when the lawyer applies it.
SPESE_GENERALI_RATE = 0.15

# The most mensilità a dismissal indemnity reaches (art. 3 D.Lgs. 23/2015, as amended by D.L. 87/2018).
MAX_MENSILITA = 36

# Opposizione a decreto ingiuntivo: days from the notification (art. 641 c.p.c.), and how far the judge may
# shorten or extend them in the decree.
OPPOSIZIONE_DI_GIORNI = 40
OPPOSIZIONE_DI_MIN_GIORNI = 10
OPPOSIZIONE_DI_MAX_GIORNI = 60


def percent(rate: float) -> str:
    """0.04 -> "4", the number alone (for a pattern that looks for it in a text)."""
    return f"{rate * 100:g}"


def pct(rate: float) -> str:
    """0.04 -> "4%", as the guides write a rate."""
    return f"{percent(rate)}%"
