"""Every behaviour runs against a scripted transport and a fake clock: no network, no waiting."""

import pytest
from resilient_http.client import ResilientClient
from resilient_http.core import (
    CircuitOpen,
    ConnectError,
    DeadlineExceeded,
    FakeClock,
    RequestTimeout,
    Response,
)
from resilient_http.policies import CircuitBreaker, State, TokenBucket
from resilient_http.transports import ScriptedTransport

OK = Response(200, body=b"ok")
UNAVAILABLE = Response(503)
URL = "https://api.example.com/rates"


def make(script, **kwargs):
    clock = FakeClock()
    transport = ScriptedTransport(clock, script)
    kwargs.setdefault("rand", lambda: 1.0)  # no jitter, so delays are predictable
    client = ResilientClient(transport, clock=clock, **kwargs)
    return client, transport, clock


# --- Retries -------------------------------------------------------------------------


def test_success_on_the_first_try():
    client, transport, clock = make([OK])
    assert client.get(URL) == OK
    assert client.log == ["attempt 1: 200"]


def test_retries_transient_failures_with_exponential_backoff():
    client, _, clock = make([UNAVAILABLE, ConnectError("reset"), UNAVAILABLE, OK])
    assert client.get(URL) == OK
    assert clock.sleeps == [0.2, 0.4, 0.8]
    assert client.log == [
        "attempt 1: 503", "sleep 0.20",
        "attempt 2: ConnectError", "sleep 0.40",
        "attempt 3: 503", "sleep 0.80",
        "attempt 4: 200",
    ]


def test_jitter_spreads_retries_out():
    client, _, clock = make([UNAVAILABLE, OK], rand=lambda: 0.25)
    client.get(URL)
    assert clock.sleeps == [0.05]


def test_client_errors_are_returned_not_retried():
    client, transport, _ = make([Response(404)])
    assert client.get(URL).status == 404
    assert len(transport.calls) == 1


def test_gives_up_after_max_attempts_and_returns_the_last_response():
    client, transport, _ = make([UNAVAILABLE] * 4)
    assert client.get(URL).status == 503
    assert len(transport.calls) == 4
    assert client.log[-1] == "give up: out of attempts"


def test_connection_errors_surface_once_retries_run_out():
    client, _, _ = make([ConnectError("refused")] * 4)
    with pytest.raises(ConnectError):
        client.get(URL)


def test_post_is_not_retried_unless_it_has_an_idempotency_key():
    client, transport, _ = make([UNAVAILABLE])
    assert client.post(URL, b"{}").status == 503
    assert client.log[-1] == "give up: not safe to repeat"

    client, transport, _ = make([UNAVAILABLE, OK])
    assert client.post(URL, b"{}", headers={"Idempotency-Key": "order-42"}) == OK


def test_retry_after_from_the_server_is_respected():
    client, _, clock = make([Response(429, {"Retry-After": "3"}), OK])
    assert client.get(URL) == OK
    assert clock.sleeps == [3.0]


# --- Timeouts and deadlines ------------------------------------------------------------


def test_slow_responses_time_out_and_are_retried():
    client, transport, clock = make([(5.0, OK), (0.1, OK)], attempt_timeout=1.0)
    assert client.get(URL) == OK
    assert client.log[0] == "attempt 1: RequestTimeout"
    assert [timeout for _, timeout in transport.calls] == [1.0, 1.0]


def test_the_overall_deadline_caps_retries_and_shrinks_the_last_timeout():
    script = [(5.0, OK)] * 10
    client, transport, clock = make(script, attempt_timeout=2.0, budget=5.0)
    with pytest.raises(RequestTimeout):
        client.get(URL)
    # 2.0 + 0.2 sleep + 2.0 + 0.4 sleep = 4.6s used, so the last attempt only gets 0.4s.
    assert [timeout for _, timeout in transport.calls] == [2.0, 2.0, 0.4]
    assert clock.now() == pytest.approx(5.0)


def test_never_sleeps_past_the_deadline():
    client, _, clock = make([Response(429, {"Retry-After": "60"})], budget=10.0)
    assert client.get(URL).status == 429
    assert clock.sleeps == []
    assert client.log[-1] == "give up: no time left to retry"


# --- Circuit breaker ---------------------------------------------------------------------


def test_the_circuit_opens_for_a_failing_host_and_fails_fast():
    def breaker(clock):
        return CircuitBreaker(clock, failure_threshold=3, reset_timeout=30)

    client, transport, _ = make([UNAVAILABLE] * 3, breaker_factory=breaker)
    with pytest.raises(CircuitOpen):
        client.get(URL)  # the 3rd failure opens the circuit, which also stops the 4th retry
    assert client.log[-1] == "attempt 4: circuit open"
    assert client.breaker_for(URL).state is State.OPEN

    with pytest.raises(CircuitOpen):
        client.get(URL)
    assert len(transport.calls) == 3  # neither refused attempt reached the network


def test_the_circuit_is_per_host_and_recovers_after_the_reset_timeout():
    def breaker(clock):
        return CircuitBreaker(clock, failure_threshold=1, reset_timeout=30)

    client, _, clock = make(
        [UNAVAILABLE, OK, OK], breaker_factory=breaker, budget=1.0
    )
    with pytest.raises(CircuitOpen):
        client.get(URL)  # one failure opens the circuit for api.example.com
    assert client.get("https://other.example.com/x") == OK  # other hosts unaffected
    with pytest.raises(CircuitOpen):
        client.get(URL)

    clock.advance(30)  # half-open: one trial call allowed
    assert client.get(URL) == OK
    assert client.breaker_for(URL).state is State.CLOSED


def test_4xx_responses_do_not_count_against_the_host():
    def breaker(clock):
        return CircuitBreaker(clock, failure_threshold=2)

    client, _, _ = make([Response(400)] * 5, breaker_factory=breaker)
    for _ in range(5):
        client.get(URL)
    assert client.breaker_for(URL).state is State.CLOSED


# --- Rate limiting ---------------------------------------------------------------------


def test_the_token_bucket_allows_a_burst_then_paces_requests():
    clock = FakeClock()
    bucket = TokenBucket(clock, rate=10, capacity=2)
    client = ResilientClient(ScriptedTransport(clock, [OK] * 4), clock=clock, rate_limiter=bucket)
    for _ in range(4):
        client.get(URL)
    assert clock.sleeps == [0.1, 0.1]  # two free, then one every 100 ms


def test_rate_limit_waits_never_exceed_the_deadline():
    clock = FakeClock()
    bucket = TokenBucket(clock, rate=0.1, capacity=1)  # one request per 10 seconds
    client = ResilientClient(ScriptedTransport(clock, [OK, OK]), clock=clock,
                             rate_limiter=bucket, budget=2.0)
    client.get(URL)
    with pytest.raises(DeadlineExceeded):
        client.get(URL)
