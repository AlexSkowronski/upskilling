"""The three resilience policies, each small and testable on its own."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto

from resilient_http.core import Clock, DeadlineExceeded, Request

# --- Retry -------------------------------------------------------------------------------


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay: float = 0.2
    max_delay: float = 5.0
    retry_statuses: frozenset[int] = frozenset({429, 502, 503, 504})
    # Repeating these has the same effect as doing them once (by the HTTP spec), so they're
    # safe to retry. A POST is only retried if it carries an Idempotency-Key header.
    idempotent_methods: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})

    def can_retry(self, request: Request) -> bool:
        return request.method.upper() in self.idempotent_methods or any(
            name.lower() == "idempotency-key" for name in request.headers
        )

    def backoff(self, attempt: int, rand: float) -> float:
        """Exponential backoff with full jitter: random in [0, min(max, base * 2^(n-1))]."""
        return min(self.max_delay, self.base_delay * 2 ** (attempt - 1)) * rand


# --- Circuit breaker (one per host) ------------------------------------------------------


class State(Enum):
    CLOSED = auto()
    OPEN = auto()
    HALF_OPEN = auto()


@dataclass
class CircuitBreaker:
    clock: Clock
    failure_threshold: int = 5
    reset_timeout: float = 30.0
    _state: State = field(default=State.CLOSED, init=False)
    _failures: int = field(default=0, init=False)
    _opened_at: float = field(default=0.0, init=False)

    @property
    def state(self) -> State:
        if self._state is State.OPEN and self.clock.now() - self._opened_at >= self.reset_timeout:
            self._state = State.HALF_OPEN
        return self._state

    def allow(self) -> bool:
        return self.state is not State.OPEN

    def record_success(self) -> None:
        self._failures = 0
        self._state = State.CLOSED

    def record_failure(self) -> None:
        self._failures += 1
        if self._state is State.HALF_OPEN or self._failures >= self.failure_threshold:
            self._state = State.OPEN
            self._opened_at = self.clock.now()


# --- Client-side rate limiting: a token bucket -------------------------------------------


@dataclass
class TokenBucket:
    """Allows short bursts up to ``capacity``, then ``rate`` requests per second on average.

    Keeping *under* a partner's rate limit is cheaper than hitting it and handling 429s.
    """

    clock: Clock
    rate: float  # tokens added per second
    capacity: int
    _tokens: float = field(init=False)
    _updated: float = field(init=False)

    def __post_init__(self) -> None:
        self._tokens = float(self.capacity)
        self._updated = self.clock.now()

    def acquire(self, max_wait: float) -> None:
        self._refill()
        if self._tokens < 1:
            wait = (1 - self._tokens) / self.rate
            if wait > max_wait:
                raise DeadlineExceeded(f"Rate limit wait of {wait:.2f}s exceeds the deadline")
            self.clock.sleep(wait)
            self._refill()
        self._tokens -= 1

    def _refill(self) -> None:
        now = self.clock.now()
        self._tokens = min(self.capacity, self._tokens + (now - self._updated) * self.rate)
        self._updated = now
