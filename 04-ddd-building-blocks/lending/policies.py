"""A domain policy: a business rule that isn't naturally owned by one entity.

Fines are a library-wide rule (the rate and cap are set by the library board), so they live
in a small, configurable object that the ``Member`` aggregate *uses*.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lending.value_objects import Money


@dataclass(frozen=True)
class FinePolicy:
    daily_rate: Money = Money(25)  # 25p per day
    cap: Money = Money(800)  # never more than £8 per item
    grace_days: int = 1  # returning a day late is free

    def fine_for(self, due_on: date, returned_on: date) -> Money:
        days_late = (returned_on - due_on).days - self.grace_days
        if days_late <= 0:
            return Money.zero()
        return min(self.daily_rate * days_late, self.cap)
