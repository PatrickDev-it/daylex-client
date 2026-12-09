"""The statistics the benches share, so two benches never compare readings by two different rules."""

from __future__ import annotations

import math


def mcnemar_p(b: int, c: int) -> float:
    """The exact two-sided McNemar p of paired outcomes: `b` items only the first got right, `c` only the second."""
    n = b + c
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2 ** n) if n else 1.0
