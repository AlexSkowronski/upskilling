# 07 · Resilient HTTP client

## The idea

Calling another service over the network means planning for it to be slow, flaky, down, or
asking you to back off. This topic builds one HTTP client that combines the standard
defences (**timeouts, an overall deadline, retries with backoff and jitter, a per-host
circuit breaker, and client-side rate limiting**) and shows how they interact. Standard
library only.

## The problem it solves

A naive `requests.get(url)` has no timeout, so one hung partner API can tie up every worker
you have. Naive retries make things worse: retrying a POST can charge a card twice; retrying
instantly, in lockstep with every other client, flattens a service that was only struggling;
retrying forever ignores the user who gave up 20 seconds ago. Each defence on its own is
simple. Getting them to work *together* is the hard part, and that's what this topic shows.

## How the code shows it

| File | What's in it |
| --- | --- |
| `core.py` | `Request`/`Response`, error types, the `Transport` port, `SystemClock` and `FakeClock` |
| `policies.py` | `RetryPolicy` (what's safe to retry, backoff with jitter), `CircuitBreaker`, `TokenBucket` |
| `client.py` | `ResilientClient`: the order the policies apply in, and a `log` of every decision |
| `transports.py` | `UrllibTransport` (real) and `ScriptedTransport` (a fake that plays back outcomes and latencies) |

**Read `client.py` first.** Its docstring explains the order: deadline → circuit breaker →
rate limiter → send → classify → maybe retry. Then read `tests/test_resilient_client.py`
from top to bottom; each test's `client.log` shows the decisions made.

**Things to notice:**

- **Only safe requests are retried.** GET/PUT/DELETE are idempotent by the HTTP spec; a POST
  is retried only with an `Idempotency-Key` header (`test_post_is_not_retried_unless...`).
- **4xx is never retried** and doesn't trip the breaker: it's the caller's bug, not the server's.
- **The deadline shrinks the last attempt's timeout** (`test_the_overall_deadline_caps...`:
  timeouts of 2.0, 2.0, then 0.4 seconds).
- **An open circuit stops retries mid-request**, so a failing host isn't hammered by your own retries.
- **`Retry-After` is respected**, but never past the deadline.
- `FakeClock` makes 60-second scenarios run in microseconds. Time is injected, never read
  directly (the "functional core, imperative shell" idea from the course's testing module).

## Trade-offs

Every retry adds load to a service that may already be struggling. Across a chain of
services, retries multiply: three layers each retrying three times means 27 calls. Retry at
one layer only, usually the outermost. Circuit breaker state here is per process, so with 20
instances each one learns about the outage separately. Libraries like `tenacity` (retries)
and `httpx` (timeouts, transports) cover most of this in production. The value of building
it once is knowing what to configure, and why.

## Further reading

- [Timeouts, retries and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)
  from the Amazon Builders' Library.
- *Release It!* (Michael Nygard): the book that named the circuit breaker and bulkhead patterns.
