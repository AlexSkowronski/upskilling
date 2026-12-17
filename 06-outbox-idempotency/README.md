# 06 · Outbox + idempotent consumers

## The idea

Two patterns that together make messaging reliable:

- **Transactional outbox** (producer side): write the outgoing message into an `outbox`
  table *in the same database transaction* as the business change. A separate relay
  publishes it afterwards. Messages are never lost, but may be published more than once.
- **Idempotent consumer** (consumer side): make processing the same message twice harmless,
  either with handlers that are naturally idempotent (upserts) or by recording each message
  id in the same transaction as the handler's changes.

Together: **at-least-once delivery + idempotent consumers = an exactly-once *effect***.

## The problem it solves

The *dual-write problem*. Saving an order and publishing "order placed" are writes to two
different systems with no shared transaction. A crash between them gives either a **lost
event** (order saved, nobody told) or a **ghost event** (everyone told, order rolled back).
It happens rarely, so it slips through testing, and then a customer never gets their
confirmation email.

## How the code shows it

Everything uses real SQLite transactions, and `crash_at("checkpoint")` simulates the
process dying at an exact line, so each failure is reproduced deterministically.

| File | What it shows |
| --- | --- |
| `naive.py` + `tests/test_dual_write_problem.py` | Both orders of dual-write, each broken by one well-timed crash |
| `outbox.py` (`OrderService`) | Order row and outbox row in **one** `with conn:` block |
| `outbox.py` (`OutboxRelay`) | Publishes in order, stops at the first failure, counts attempts, dead-letters poison messages |
| `consumers.py` | `IdempotentConsumer` (dedup marker in the same transaction), plus a naturally idempotent upsert |
| `tests/test_idempotent_consumers.py` | The last test: crashes in the relay *and* duplicate delivery, and the points are still right |

**Read in this order:** `naive.py` → `test_dual_write_problem.py` → `outbox.py` →
`test_outbox.py` → `consumers.py` → `test_idempotent_consumers.py`.

**Things to notice:**

- `test_both_work_fine_when_nothing_crashes`: the naive code passes ordinary tests. That's
  why this bug reaches production.
- `test_a_relay_crash_after_publishing_causes_a_duplicate`: the outbox doesn't *prevent*
  duplicates; it moves the problem to where it can be solved.
- `test_a_failed_handler_rolls_back_its_marker_so_the_retry_works`: the dedup marker and the
  handler's changes must commit together, or you've just moved the dual-write to the consumer.

## Trade-offs

- **Latency:** messages go out when the relay next runs (polling), not instantly. Production
  setups poll every second or so, or read the database's change log (CDC tools such as Debezium).
- **Ordering vs availability:** stopping at a stuck message keeps order but delays everything
  behind it. Dead-lettering unblocks the queue but means a human has to look at the dead message.
- **Housekeeping:** published outbox rows and old `processed_messages` rows must be cleaned
  up eventually.
- If the consumer's side effect is outside its database (e.g. calling a payment API), the
  dedup marker can't share a transaction with it. Then you need the *downstream* API to accept
  an idempotency key (see topic 01's adapter, which passes one).

## Further reading

- [Pattern: Transactional outbox](https://microservices.io/patterns/data/transactional-outbox.html)
  by Chris Richardson.
- *Designing Data-Intensive Applications* (Kleppmann), chapter 11, on exactly-once semantics.
