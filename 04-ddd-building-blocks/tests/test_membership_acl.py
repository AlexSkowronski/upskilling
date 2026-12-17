from datetime import date

import pytest
from lending.membership_acl import BorrowerProfile, MembershipNotValid, Patron, to_borrower

TODAY = date(2026, 3, 2)


def patron(**overrides) -> Patron:
    fields = {"patron_no": 42, "full_name": "Ada Lovelace", "tier": "student",
              "expires_on": date(2027, 1, 1)}
    return Patron(**(fields | overrides))


def test_translates_the_other_contexts_model_into_ours():
    assert to_borrower(patron(), TODAY) == BorrowerProfile("M000042", loan_limit=8)


@pytest.mark.parametrize(
    "overrides",
    [{"suspended": True}, {"expires_on": date(2026, 3, 1)}, {"tier": "platinum"}],
)
def test_invalid_memberships_are_stopped_at_the_border(overrides):
    with pytest.raises(MembershipNotValid):
        to_borrower(patron(**overrides), TODAY)


def test_lending_never_sees_membership_details():
    profile = to_borrower(patron(), TODAY)
    assert not hasattr(profile, "full_name")
    assert not hasattr(profile, "tier")
