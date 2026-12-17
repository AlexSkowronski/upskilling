"""The problem: crash between the database write and the publish, in either order."""

import pytest
from reliable_messaging.infra import Crash, InMemoryBroker, connect, crash_at
from reliable_messaging.naive import NaiveOrderService


def orders(conn) -> list[str]:
    return [row[0] for row in conn.execute("SELECT order_id FROM orders")]


def test_commit_then_publish_loses_the_event_on_a_crash():
    conn, broker = connect(), InMemoryBroker()
    service = NaiveOrderService(conn, broker, checkpoint=crash_at("after_commit"))
    with pytest.raises(Crash):
        service.place_order_commit_then_publish("O1", "ada", 2500)
    assert orders(conn) == ["O1"]  # the order exists...
    assert broker.published == []  # ...but nobody was told: no email, no points, no shipping


def test_publish_then_commit_sends_a_ghost_event_on_a_crash():
    conn, broker = connect(), InMemoryBroker()
    service = NaiveOrderService(conn, broker, checkpoint=crash_at("after_publish"))
    with pytest.raises(Crash):
        service.place_order_publish_then_commit("O1", "ada", 2500)
    assert orders(conn) == []  # the order was rolled back...
    assert len(broker.published) == 1  # ...but everyone was told it exists


def test_both_work_fine_when_nothing_crashes():
    conn, broker = connect(), InMemoryBroker()
    service = NaiveOrderService(conn, broker)
    service.place_order_commit_then_publish("O1", "ada", 2500)
    service.place_order_publish_then_commit("O2", "bob", 1000)
    assert orders(conn) == ["O1", "O2"]
    assert len(broker.published) == 2  # which is why this bug survives code review and testing
