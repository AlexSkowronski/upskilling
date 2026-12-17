"""Transports: the real one (standard library ``urllib``) and a scripted fake for tests.

The client only knows the ``Transport`` protocol, so every resilience behaviour can be
tested against ``ScriptedTransport`` with a ``FakeClock``: no network, no real waiting.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request

from resilient_http.core import (
    ConnectError,
    FakeClock,
    Request,
    RequestTimeout,
    Response,
)


class UrllibTransport:
    """A real transport. Not used by the tests, which never touch the network."""

    def send(self, request: Request, timeout: float) -> Response:
        req = urllib.request.Request(
            request.url, data=request.body, headers=dict(request.headers), method=request.method
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return Response(resp.status, dict(resp.headers), resp.read())
        except urllib.error.HTTPError as exc:  # 4xx/5xx still carry a response
            return Response(exc.code, dict(exc.headers or {}), exc.read())
        except TimeoutError as exc:
            raise RequestTimeout(str(exc)) from exc
        except (urllib.error.URLError, ConnectionError, socket.gaierror) as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError):
                raise RequestTimeout(str(exc)) from exc
            raise ConnectError(str(exc)) from exc


type Step = Response | Exception | tuple[float, Response | Exception]


class ScriptedTransport:
    """Plays back a script of outcomes, one per call.

    Each step is a ``Response``, an exception to raise, or ``(latency, outcome)``. If the
    latency is longer than the attempt's timeout, the clock moves on by the timeout and
    ``RequestTimeout`` is raised, just like a real slow server.
    """

    def __init__(self, clock: FakeClock, script: list[Step]) -> None:
        self._clock = clock
        self._script = list(script)
        self.calls: list[tuple[Request, float]] = []

    def send(self, request: Request, timeout: float) -> Response:
        self.calls.append((request, round(timeout, 6)))
        if not self._script:
            raise AssertionError("ScriptedTransport ran out of steps")
        step = self._script.pop(0)
        latency, outcome = step if isinstance(step, tuple) else (0.0, step)
        if latency > timeout:
            self._clock.advance(timeout)
            raise RequestTimeout(f"no response within {timeout:.2f}s")
        self._clock.advance(latency)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
