"""Tests for the layered version. They pass, but count the patches needed to get there.

Because ``BookingService`` builds its own database connection and emailer and reads the
clock directly, every test has to reach inside its modules and replace things. Compare the
size of the ``layered`` fixture below with the hexagonal tests, which needed none of this.
"""

import pytest
from booking_layered import api, service
from booking_layered.service import BookingService

from .conftest import NOW, at


@pytest.fixture
def layered(monkeypatch):
    sent = []
    monkeypatch.setattr(service, "DB_PATH", ":memory:")  # 1. avoid writing a real file
    monkeypatch.setattr(service, "_now", lambda: NOW)  # 2. freeze the clock
    monkeypatch.setattr(  # 3. stop real SMTP calls
        service.SmtpEmailer, "send", lambda self, to, subject, body: sent.append(subject)
    )
    svc = BookingService()
    svc.dao.add_room("R1", "Ada Lovelace room", 6)
    # 4. the API creates its own service, so patch that too, or it gets an empty database
    monkeypatch.setattr(api, "BookingService", lambda: svc)
    return svc, sent


def test_book_and_clash(layered):
    svc, sent = layered
    svc.book("R1", at(10).isoformat(), at(11).isoformat(), "ada", 3)
    with pytest.raises(ValueError, match="not available"):
        svc.book("R1", at(10).isoformat(), at(11).isoformat(), "bob", 3)
    assert sent == ["Booking confirmed"]


def test_api_status_codes_depend_on_error_wording(layered):
    body = {"room_id": "R1", "start": at(10).isoformat(), "end": at(11).isoformat(),
            "user": "ada", "attendees": 3}
    assert api.handle_post_booking(body)[0] == 201
    assert api.handle_post_booking(body)[0] == 409  # works only because the text says so
    assert api.handle_post_booking({**body, "room_id": "X"})[0] == 404
    # Capacity is a business rule violation, but it comes back as a generic 400:
    assert api.handle_post_booking({**body, "attendees": 99, "start": at(12).isoformat(),
                                    "end": at(13).isoformat()})[0] == 400


def test_cancel(layered):
    svc, sent = layered
    booking = svc.book("R1", at(10).isoformat(), at(11).isoformat(), "ada", 3)
    with pytest.raises(ValueError, match="only the person"):
        svc.cancel(booking["booking_id"], "bob")
    svc.cancel(booking["booking_id"], "ada")
    assert sent == ["Booking confirmed", "Booking cancelled"]
