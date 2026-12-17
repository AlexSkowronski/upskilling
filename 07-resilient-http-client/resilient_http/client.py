"""The resilient client: every policy combined, in a deliberate order.

For each request:

1. **Deadline.** The whole call, retries included, must finish within ``budget`` seconds.
   Each attempt's timeout is the smaller of ``attempt_timeout`` and the time left, so a
   request never outlives its caller's patience.
2. **Circuit breaker (per host).** If the host has been failing, refuse immediately
   (``CircuitOpen``) instead of adding load to a struggling service. This is *not* retried.
3. **Rate limiter.** Every attempt, retries included, needs a token.
4. **Send**, then classify the outcome:
   * a 2xx/3xx/4xx response is returned as-is (4xx is the *caller's* problem, so retrying
     won't help, and it doesn't count against the host's breaker);
   * 429/502/503/504, timeouts and connection errors are retryable, if the request is safe
     to repeat and there are attempts and time left;
   * a ``Retry-After`` header from the server is respected.

``log`` records every decision, so the tests (and you) can see exactly what happened.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from urllib.parse import urlsplit

from resilient_http.core import (
    CircuitOpen,
    Clock,
    ConnectError,
    DeadlineExceeded,
    Request,
    RequestTimeout,
    Response,
    SystemClock,
    Transport,
)
from resilient_http.policies import CircuitBreaker, RetryPolicy, TokenBucket


class ResilientClient:
    def __init__(
        self,
        transport: Transport,
        *,
        clock: Clock | None = None,
        retry: RetryPolicy | None = None,
        attempt_timeout: float = 2.0,
        budget: float = 10.0,
        breaker_factory: Callable[[Clock], CircuitBreaker] | None = None,
        rate_limiter: TokenBucket | None = None,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self._transport = transport
        self._clock = clock or SystemClock()
        self._retry = retry or RetryPolicy()
        self._attempt_timeout = attempt_timeout
        self._budget = budget
        self._breaker_factory = breaker_factory or (lambda c: CircuitBreaker(c))
        self._breakers: dict[str, CircuitBreaker] = {}
        self._limiter = rate_limiter
        self._rand = rand
        self.log: list[str] = []

    def breaker_for(self, url: str) -> CircuitBreaker:
        host = urlsplit(url).hostname or ""
        if host not in self._breakers:
            self._breakers[host] = self._breaker_factory(self._clock)
        return self._breakers[host]

    def get(self, url: str, **kwargs) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, body: bytes, **kwargs) -> Response:
        return self.request("POST", url, body=body, **kwargs)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: Mapping[str, str] | None = None,
        body: bytes | None = None,
        budget: float | None = None,
    ) -> Response:
        request = Request(method.upper(), url, dict(headers or {}), body)
        deadline = self._clock.now() + (budget if budget is not None else self._budget)
        breaker = self.breaker_for(url)
        attempt = 0

        while True:
            attempt += 1
            remaining = deadline - self._clock.now()
            if remaining <= 0:
                raise DeadlineExceeded(f"{method} {url} ran out of time after {attempt - 1} tries")
            if not breaker.allow():
                self.log.append(f"attempt {attempt}: circuit open")
                raise CircuitOpen(f"{urlsplit(url).hostname} is failing; not calling it")
            if self._limiter:
                self._limiter.acquire(max_wait=remaining)

            timeout = min(self._attempt_timeout, deadline - self._clock.now())
            outcome: Response | Exception
            try:
                outcome = self._transport.send(request, timeout=timeout)
            except (ConnectError, RequestTimeout) as exc:
                breaker.record_failure()
                outcome = exc
                self.log.append(f"attempt {attempt}: {type(exc).__name__}")
            else:
                self.log.append(f"attempt {attempt}: {outcome.status}")
                if outcome.status >= 500:
                    breaker.record_failure()
                else:
                    breaker.record_success()
                if outcome.status not in self._retry.retry_statuses:
                    return outcome

            delay = self._next_delay(request, attempt, outcome, deadline)
            if delay is None:
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            self.log.append(f"sleep {delay:.2f}")
            self._clock.sleep(delay)

    def _next_delay(
        self, request: Request, attempt: int, outcome: Response | Exception, deadline: float
    ) -> float | None:
        """How long to wait before retrying, or None to give up and surface ``outcome``."""
        if not self._retry.can_retry(request):
            self.log.append("give up: not safe to repeat")
            return None
        if attempt >= self._retry.max_attempts:
            self.log.append("give up: out of attempts")
            return None
        delay = self._retry.backoff(attempt, self._rand())
        if isinstance(outcome, Response) and "Retry-After" in outcome.headers:
            delay = max(delay, float(outcome.headers["Retry-After"]))
        if self._clock.now() + delay >= deadline:
            self.log.append("give up: no time left to retry")
            return None
        return delay
