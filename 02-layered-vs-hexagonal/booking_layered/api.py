"""Top layer: turns a request body into a service call and an HTTP-style response.

The service only raises ``ValueError``, so the API has to guess the status code from the
*message text*. Reword an error message in ``service.py`` and a 409 silently becomes a 400.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from booking_layered.service import BookingService


def handle_post_booking(body: Mapping[str, Any]) -> tuple[int, dict]:
    service = BookingService()
    try:
        booking = service.book(
            body["room_id"], body["start"], body["end"], body["user"], int(body["attendees"])
        )
    except KeyError as exc:
        return 400, {"error": f"missing field {exc}"}
    except ValueError as exc:
        message = str(exc)
        if "not found" in message:
            return 404, {"error": message}
        if "not available" in message:
            return 409, {"error": message}
        return 400, {"error": message}
    return 201, booking
