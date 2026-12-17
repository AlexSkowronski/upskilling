"""The fix on the producer side: the transactional outbox and its relay."""

import pytest
from reliable_messaging.infra import Crash, InMemoryBroker, connect, crash_at
from reliable_messaging.outbox import OrderService, OutboxRelay


def statuses(conn) -> list[tuple[str, int]]:
    return conn.execute("SELECT status, attempts FROM outbox ORDER BY seq").fetchall()


def test_order_and_message_commit_together():
    conn, broker = connect(), InMemoryBroker()
    OrderService(conn).place_order("O1", "ada", 2500)
    assert statuses(conn) == [("pending", 0)]
    assert broker.published == []  # the request itself never touches the broker

    assert OutboxRelay(conn, broker).run_once().published == 1
    assert broker.published[0].payload == {"order_id": "O1", "customer_id": "ada",
                                           "total_pence": 2500}
    assert statuses(conn) == [("published", 0)]


def test_a_crash_mid_transaction_leaves_neither_row():
    conn = connect()
    with pytest.raises(Crash):
        OrderService(conn, checkpoint=crash_at("before_outbox_write")).place_order("O1", "a", 1)
    assert conn.execute("SELECT COUNT(*) FROM orders").fetchone() == (0,)
    assert statuses(conn) == []


def test_a_broker_outage_delays_messages_but_never_loses_them():
    conn, broker = connect(), InMemoryBroker()
    service, relay = OrderService(conn), OutboxRelay(conn, broker)
    for i in range(3):
        service.place_order(f"O{i}", "ada", 100)

    broker.available = False
    report = relay.run_once()
    assert (report.published, report.failed) == (0, 1)  # stopped at the first failure
    assert statuses(conn) == [("pending", 1), ("pending", 0), ("pending", 0)]
    assert conn.execute("SELECT last_error FROM outbox WHERE seq = 1").fetchone() == (
        "broker is down",
    )

    broker.available = True
    assert relay.run_once().published == 3
    assert [m.payload["order_id"] for m in broker.published] == ["O0", "O1", "O2"]  # in order


def test_a_relay_crash_after_publishing_causes_a_duplicate():
    conn, broker = connect(), InMemoryBroker()
    OrderService(conn).place_order("O1", "ada", 2500)

    with pytest.raises(Crash):
        OutboxRelay(conn, broker, checkpoint=crash_at("after_publish_before_mark")).run_once()
    assert len(broker.published) == 1
    assert statuses(conn) == [("pending", 0)]  # it doesn't know the publish succeeded

    OutboxRelay(conn, broker).run_once()  # restarted relay
    first, second = broker.published
    assert first.message_id == second.message_id  # same message, delivered twice


def test_a_message_that_keeps_failing_goes_to_the_dead_letter_state():
    conn, broker = connect(), InMemoryBroker()
    OrderService(conn).place_order("O1", "ada", 100)
    OrderService(conn).place_order("O2", "ada", 100)
    relay = OutboxRelay(conn, broker, max_attempts=3)

    broker.available = False
    reports = [relay.run_once() for _ in range(3)]
    assert [r.dead for r in reports] == [0, 0, 1]
    assert statuses(conn) == [("dead", 3), ("pending", 0)]

    broker.available = True
    relay.run_once()
    assert [m.payload["order_id"] for m in broker.published] == ["O2"]  # no longer blocked
    assert relay.pending_count() == 0
