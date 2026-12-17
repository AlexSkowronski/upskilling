# Upskilling

Small, focused Python projects for learning software design and architecture.
Each topic lives in its own numbered folder with a short explanation, working code and tests.

## How it works

1. Alex picks a topic.
2. Claude builds it on its own branch and opens a pull request.
3. Alex reviews the pull request later, reading the topic README first, then the code and tests.

## Topics

| # | Topic | Folder |
| --- | --- | --- |
| 01 | Design patterns: 15 patterns in realistic Python | [`01-design-patterns`](01-design-patterns/) |
| 02 | Layered vs hexagonal: one booking service built both ways | [`02-layered-vs-hexagonal`](02-layered-vs-hexagonal/) |
| 03 | SOLID refactors: a realistic before → after for each principle | [`03-solid-refactors`](03-solid-refactors/) |
| 04 | DDD building blocks: a library lending domain with aggregates and events | [`04-ddd-building-blocks`](04-ddd-building-blocks/) |
| 05 | Modular monolith: modules with boundaries enforced by a test | [`05-modular-monolith`](05-modular-monolith/) |
| 06 | Outbox + idempotency: reliable messaging, with crashes simulated | [`06-outbox-idempotency`](06-outbox-idempotency/) |
| 07 | Resilient HTTP client: timeouts, retries, circuit breaker, rate limiting | [`07-resilient-http-client`](07-resilient-http-client/) |
| 08 | Testing strategy: fakes vs mocks, golden master, contract and property tests | [`08-testing-strategy`](08-testing-strategy/) |
| 09 | Event-driven saga: choreography vs orchestration with compensations | [`09-event-driven-saga`](09-event-driven-saga/) |

## Running the code

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                    # install dev tools
uv run pytest              # run every topic's tests
uv run pytest 01-example   # run one topic
uv run ruff check .        # lint
```
