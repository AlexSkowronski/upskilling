"""Basic types: requests, responses, errors, the Transport port, and clocks."""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes | None = None


@dataclass(frozen=True)
class Response:
    status: int
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""


class HttpClientError(Exception):
    """Base class for everything the client raises."""


class ConnectError(HttpClientError):
    """Couldn't reach the server (DNS failure, connection refused or reset)."""


class RequestTimeout(HttpClientError):
    """One attempt took longer than its timeout."""


class DeadlineExceeded(HttpClientError):
    """The whole request, including retries, ran out of time."""


class CircuitOpen(HttpClientError):
    """The host has been failing; calls are refused without trying."""


class Transport(Protocol):
    """The port the client sends through. Real: ``UrllibTransport``. Tests: a scripted fake."""

    def send(self, request: Request, timeout: float) -> Response: ...


class Clock(Protocol):
    def now(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class FakeClock:
    """Time only moves when something sleeps or takes time, so tests run instantly."""

    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(round(seconds, 6))
        self.t += seconds

    def advance(self, seconds: float) -> None:
        self.t += seconds
