"""Value objects: defined entirely by their values, immutable, and valid from birth.

Two ``Isbn("978-0-13-468599-1")`` objects are interchangeable, just as one £5 note is as
good as another. Because a value object validates itself in ``__post_init__``, any ``Isbn``
or ``Money`` you hold is guaranteed valid, so the rest of the code never re-checks it.

Compare passing ``str`` and ``int`` around: an ISBN string might be malformed, and an int of
pence might be confused with pounds. These are sometimes called "primitive obsession" bugs.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import NewType

MemberId = NewType("MemberId", str)
CopyId = NewType("CopyId", str)


@dataclass(frozen=True)
class Isbn:
    value: str

    def __post_init__(self) -> None:
        digits = self.value.replace("-", "").replace(" ", "")
        if len(digits) != 13 or not digits.isdigit():
            raise ValueError(f"ISBN-13 must be 13 digits: {self.value!r}")
        weighted = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits[:12]))
        if (10 - weighted % 10) % 10 != int(digits[12]):
            raise ValueError(f"ISBN checksum failed: {self.value!r}")
        object.__setattr__(self, "value", digits)  # normalise: equal ISBNs compare equal

    def __str__(self) -> str:
        d = self.value
        return f"{d[:3]}-{d[3]}-{d[4:6]}-{d[6:12]}-{d[12]}"


@dataclass(frozen=True, order=True)
class Money:
    """GBP in whole pence. Integers avoid float rounding; one currency keeps the example small."""

    pence: int

    def __post_init__(self) -> None:
        if self.pence < 0:
            raise ValueError("Money cannot be negative")

    @classmethod
    def gbp(cls, pounds: str) -> Money:
        pence = Decimal(pounds) * 100
        if pence != pence.to_integral_value():
            raise ValueError(f"Too many decimal places: {pounds}")
        return cls(int(pence))

    @classmethod
    def zero(cls) -> Money:
        return cls(0)

    def __add__(self, other: Money) -> Money:
        return Money(self.pence + other.pence)

    def __sub__(self, other: Money) -> Money:
        return Money(self.pence - other.pence)  # raises if it would go negative

    def __mul__(self, times: int) -> Money:
        return Money(self.pence * times)

    def __bool__(self) -> bool:
        return self.pence != 0

    def __str__(self) -> str:
        return f"£{self.pence // 100}.{self.pence % 100:02d}"
