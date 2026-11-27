"""Bound whole requests, including preflight, before allocating model work."""
from collections import Counter
from collections.abc import Callable

# Runs one holder - one key - has under way at once. A client that sends more waits for a slot (429, Retry-After).
RUNS_PER_HOLDER = 3


class Capacity:
    def __init__(self, total: int = 12, per_holder: int = RUNS_PER_HOLDER) -> None:
        self.total = total
        self.per_holder = per_holder
        self.holders: Counter[str] = Counter()

    def take(self, holder: str) -> Callable[[], None] | None:
        if sum(self.holders.values()) >= self.total or self.holders[holder] >= self.per_holder:
            return None
        self.holders[holder] += 1
        released = False

        def release() -> None:
            nonlocal released
            if not released:
                released = True
                self.holders[holder] -= 1
                if not self.holders[holder]:
                    del self.holders[holder]
        return release
