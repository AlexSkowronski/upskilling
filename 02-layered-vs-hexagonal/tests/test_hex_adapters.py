"""Inbound and outbound adapters: thin translation layers, so the tests are thin too."""

import io
import sqlite3

from booking_hexagonal.adapters.inbound.cli import run
from booking_hexagonal.adapters.outbound.email_notifier import EmailNotifier
from booking_hexagonal.bootstrap import build_app

from .conftest import ROOMS, Clock, Ids, at

BODY = {"room_id": "R1", "start": at(10).isoformat(), "end": at(11).isoformat(), "attendees": 3}


def test_http_created(app):
    status, body = app.http.post_booking(BODY, user="ada")
    assert status == 201
    assert body["booking_id"] == "B1"
    assert body["status"] == "confirmed"


def test_http_maps_errors_by_type_not_message(app):
    app.http.post_booking(BODY, user="ada")
    assert app.http.post_booking(BODY, user="bob")[0] == 409
    assert app.http.post_booking({**BODY, "room_id": "NOPE"}, user="bob")[0] == 404
    assert app.http.post_booking({**BODY, "attendees": 99}, user="bob")[0] == 422
    assert app.http.delete_booking("B1", user="mallory")[0] == 403
    assert app.http.delete_booking("B1", user="ada")[0] == 200


def test_http_rejects_malformed_input(app):
    assert app.http.post_booking({"room_id": "R1"}, user="ada")[0] == 400
    assert app.http.post_booking({**BODY, "start": "next tuesday"}, user="ada")[0] == 400


def test_cli_uses_the_same_use_cases(app):
    out = io.StringIO()
    argv = ["book", "--room", "R1", "--user", "ada", "--start", at(10).isoformat(),
            "--end", at(11).isoformat(), "--attendees", "2"]
    assert run(argv, app.book_room, app.cancel_booking, out) == 0
    assert run(argv, app.book_room, app.cancel_booking, out) == 1  # same slot again
    assert out.getvalue().splitlines() == ["Booked B1", "Error: Ada Lovelace room is already "
                                           "booked at that time"]


def test_email_notifier_builds_messages_without_smtp():
    sent = []
    notifier = EmailNotifier(sent.append, address_for=lambda user: f"{user}@example.com")
    app = build_app(ROOMS, notifier, clock=Clock(), new_id=Ids())
    app.http.post_booking(BODY, user="ada")

    [message] = sent
    assert message["To"] == "ada@example.com"
    assert message["Subject"] == "Booked: Ada Lovelace room"
    assert "Tue 06 Jan, 10:00–11:00 UTC" in message.get_content()


def test_whole_app_runs_on_sqlite_by_changing_one_argument(notifier):
    app = build_app(ROOMS, notifier, db=sqlite3.connect(":memory:"), clock=Clock(), new_id=Ids())
    assert app.http.post_booking(BODY, user="ada")[0] == 201
    assert app.http.post_booking(BODY, user="bob")[0] == 409
