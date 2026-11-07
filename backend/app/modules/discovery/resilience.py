"""Provider resilience primitives. OWNER: Huzaifa.

Stdlib-only building blocks so they can be tested without third-party packages:

- :class:`RetryPolicy` / :func:`retry_async` - bounded exponential backoff.
- :class:`CircuitBreaker` - closed / open / half-open state machine.
- :func:`with_timeout` - timeout wrapper for provider calls that are not HTTPX.

The shared Redis token bucket in ``app.core.rate_limit`` (OWNER: Ali) is not
implemented yet, so Stage A deliberately does not depend on it. A Redis-backed
limiter will be layered around these primitives once that interface exists.
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

T = TypeVar("T")


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when a call is rejected because the circuit is open."""

    retryable = False

    def __init__(self, message: str = "circuit breaker is open") -> None:
        super().__init__(message)


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff configuration.

    ``delay_for`` uses a one-based attempt number: the delay after the first
    failed attempt is ``base_delay``.
    """

    max_attempts: int = 3
    base_delay: float = 0.25
    max_delay: float = 4.0
    jitter: float = 0.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.base_delay < 0 or self.max_delay < 0:
            raise ValueError("retry delays must not be negative")
        if self.max_delay < self.base_delay:
            raise ValueError("max_delay must be greater than or equal to base_delay")
        if not 0 <= self.jitter <= 1:
            raise ValueError("jitter must be between 0 and 1")

    def delay_for(self, attempt: int, *, rng: Callable[[], float] = random.random) -> float:
        """Return the backoff delay after a one-based ``attempt``."""

        if attempt < 1:
            raise ValueError("attempt must be at least 1")

        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        if self.jitter:
            delay += delay * self.jitter * rng()
        return delay


def default_retry_if(exc: BaseException) -> bool:
    """Retry only exceptions that explicitly opt in via ``retryable = True``."""

    return bool(getattr(exc, "retryable", False))


async def retry_async(
    operation: Callable[[], Awaitable[T]],
    *,
    policy: RetryPolicy | None = None,
    retry_if: Callable[[BaseException], bool] = default_retry_if,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run ``operation`` with bounded retries.

    A ``retry_after`` attribute on a retryable exception (seconds) is honoured
    in preference to the exponential backoff for that attempt.
    """

    active_policy = policy or RetryPolicy()

    for attempt in range(1, active_policy.max_attempts + 1):
        try:
            return await operation()
        except Exception as exc:
            if not retry_if(exc) or attempt >= active_policy.max_attempts:
                raise

            retry_after = getattr(exc, "retry_after", None)
            if isinstance(retry_after, (int, float)) and retry_after >= 0:
                delay = float(retry_after)
            else:
                delay = active_policy.delay_for(attempt)

            await sleep(delay)

    # The loop always returns or raises, but keep a defensive guard for typing.
    raise RuntimeError("retry loop exited unexpectedly")


class CircuitBreaker:
    """Minimal single-process circuit breaker.

    The breaker is intentionally not thread-safe; async workers (ARQ) run one
    coroutine per provider call and are expected to share an instance within a
    process. A Redis-backed breaker can replace this later if needed.
    """

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        reset_timeout: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if reset_timeout < 0:
            raise ValueError("reset_timeout must not be negative")

        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout
        self._clock = clock

        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at: float | None = None
        self._half_open_in_flight = False

    @property
    def state(self) -> CircuitState:
        self._refresh_state()
        return self._state

    @property
    def failure_count(self) -> int:
        return self._failures

    def before_call(self) -> None:
        """Allow the call or raise :class:`CircuitOpenError`."""

        self._refresh_state()

        if self._state is CircuitState.OPEN:
            raise CircuitOpenError("circuit breaker is open")

        if self._state is CircuitState.HALF_OPEN:
            if self._half_open_in_flight:
                raise CircuitOpenError("circuit breaker is half-open and already probing")
            self._half_open_in_flight = True

    def record_success(self) -> None:
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at = None
        self._half_open_in_flight = False

    def record_failure(self) -> None:
        if self._state is CircuitState.HALF_OPEN:
            self._open()
            return

        self._failures += 1
        if self._failures >= self._failure_threshold:
            self._open()

    def _open(self) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = self._clock()
        self._half_open_in_flight = False

    def _refresh_state(self) -> None:
        if self._state is not CircuitState.OPEN or self._opened_at is None:
            return

        if self._clock() - self._opened_at >= self._reset_timeout:
            self._state = CircuitState.HALF_OPEN
            self._half_open_in_flight = False


async def with_timeout(awaitable: Awaitable[T], seconds: float) -> T:
    """Await ``awaitable`` with a hard timeout."""

    if seconds <= 0:
        raise ValueError("seconds must be greater than zero")
    return await asyncio.wait_for(awaitable, timeout=seconds)
