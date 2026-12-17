"""Bounded contexts and an anti-corruption layer (ACL).

The library has two contexts that both talk about "members", meaning different things:

* **Membership** (sign-ups, renewals, tiers) has a ``Patron`` with a name, address, tier and
  expiry date. It belongs to another team, and its model changes on their schedule.
* **Lending** (this package) only cares about *who may borrow, and how many items*.

Rather than letting ``Patron`` leak into lending code, this module translates it into the
lending context's own small ``BorrowerProfile``. If Membership renames a tier or adds a field,
this file is the only one in lending that changes. That's the ACL's job.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from lending.value_objects import MemberId


# --- The Membership context's model (owned by another team) ------------------------------
@dataclass(frozen=True)
class Patron:
    patron_no: int
    full_name: str
    tier: str  # "standard" | "student" | "premium" | "staff", as Membership defines them
    expires_on: date
    suspended: bool = False


# --- The Lending context's model ---------------------------------------------------------
@dataclass(frozen=True)
class BorrowerProfile:
    member_id: MemberId
    loan_limit: int


class MembershipNotValid(Exception):
    pass


_LOAN_LIMITS = {"standard": 5, "student": 8, "premium": 10, "staff": 15}


def to_borrower(patron: Patron, today: date) -> BorrowerProfile:
    if patron.suspended:
        raise MembershipNotValid(f"Patron {patron.patron_no} is suspended")
    if patron.expires_on < today:
        raise MembershipNotValid(f"Patron {patron.patron_no} expired on {patron.expires_on}")
    try:
        limit = _LOAN_LIMITS[patron.tier]
    except KeyError:
        # Fail loudly on a tier we don't understand rather than guessing a limit.
        raise MembershipNotValid(f"Unknown membership tier {patron.tier!r}") from None
    return BorrowerProfile(MemberId(f"M{patron.patron_no:06d}"), limit)
