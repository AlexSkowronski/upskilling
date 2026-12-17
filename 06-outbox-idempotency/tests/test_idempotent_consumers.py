"""The fix on the consumer side: make duplicates harmless."""

import pytest
from reliable_messaging.consumers import (
    IdempotentConsumer,
    award_loyalty_points,
    naive_consumer,
    points_for,
    upsert_order_summary,
)
from reliable_messaging.infra import Crash, InMemoryBroker, Message, connect, crash_at
from reliable_messaging.outbox import OrderService, OutboxRelay

MSG = Message("m-1", "orders.placed", {"order_id": "O1", "customer_id": "ada", "total_pence": 2599})


def test_a_naive_consumer_double_counts_a_duplicate():
    conn = connect()
    consume = naive_consumer(conn, award_loyalty_points)
    consume(MSG)
    consume(MSG)
    assert points_for(conn, "ada") == 50  # should be 25


def test_an_idempotent_consumer_applies_each_message_once():
    conn = connect()
    consume = IdempotentConsumer("loyalty", conn, award_loyalty_points)
    consume(MSG)
    consume(MSG)
    assert points_for(conn, "ada") == 25
    assert consume.duplicates_skipped == 1


def test_deduplication_is_per_consumer():
    conn = connect()
    IdempotentConsumer("loyalty", conn, award_loyalty_points)(MSG)
    IdempotentConsumer("summaries", conn, upsert_order_summary)(MSG)  # not skipped
    assert conn.execute("SELECT COUNT(*) FROM order_summaries").fetchone() == (1,)


def test_a_naturally_idempotent_handler_needs_no_deduplication():
    conn = connect()
    consume = naive_consumer(conn, upsert_order_summary)
    for _ in range(3):
        consume(MSG)
    assert conn.execute("SELECT * FROM order_summaries").fetchall() == [("O1", "ada", 2599)]


def test_a_failed_handler_rolls_back_its_marker_so_the_retry_works():
    conn = connect()
    calls = {"n": 0}

    def flaky(c, message):
        calls["n"] += 1
        award_loyalty_points(c, message)
        if calls["n"] == 1:
            raise Crash("handler died after writing points")

    consume = IdempotentConsumer("loyalty", conn, flaky)
    with pytest.raises(Crash):
        consume(MSG)
    assert points_for(conn, "ada") == 0  # the partial write rolled back with the marker
    consume(MSG)  # redelivery: not treated as a duplicate
    assert points_for(conn, "ada") == 25


def test_end_to_end_crashes_everywhere_still_give_exactly_once_effects():
    """At-least-once delivery + idempotent consumer = an exactly-once *effect*."""
    conn, broker = connect(), InMemoryBroker()
    consumer = IdempotentConsumer("loyalty", conn, award_loyalty_points)
    broker.subscribe("orders.placed", consumer)

    OrderService(conn).place_order("O1", "ada", 4000)
    OrderService(conn).place_order("O2", "ada", 1000)

    with pytest.raises(Crash):  # relay dies after publishing O1, before marking it
        OutboxRelay(conn, broker, checkpoint=crash_at("after_publish_before_mark")).run_once()
    OutboxRelay(conn, broker).run_once()  # restart: republishes O1, then O2
    assert len(broker.published) == 3

    assert broker.deliver() == 3
    assert points_for(conn, "ada") == 50  # 40 + 10, the duplicate O1 was skipped
    assert consumer.duplicates_skipped == 1
