"""Resilience primitive tests. OWNER: Huzaifa."""

from __future__ import annotations

import asyncio

import pytest

from app.modules.discovery.resilience import (
    CircuitBreaker,
    CircuitOpenError,
    CircuitState,
    RetryPolicy,
    retry_async,
    with_timeout,
)


class RetryableError(Exception):
    retryable = True


class PermanentError(Exception):
    retryable = False


def test_retry_policy_exponential_backoff_is_capped() -> None:
    policy = RetryPolicy(max_attempts=5, base_delay=1.0, max_delay=5.0)

    assert [policy.delay_for(attempt) for attempt in range(1, 6)] == [1.0, 2.0, 4.0, 5.0, 5.0]


def test_retry_policy_validation() -> None:
    with pytest.raises(ValueError):
        RetryPolicy(max_attempts=0)

    with pytest.raises(ValueError):
        RetryPolicy(base_delay=2.0, max_delay=1.0)

    with pytest.raises(ValueError):
        RetryPolicy(jitter=1.5)


@pytest.mark.asyncio
async def test_retry_async_retries_retryable_and_returns_result() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    async def operation() -> str:
        attempts.append(1)
        if len(attempts) < 3:
            raise RetryableError("try again")
        return "ok"

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    result = await retry_async(
        operation,
        policy=RetryPolicy(max_attempts=3, base_delay=0.5, max_delay=5.0),
        sleep=sleep,
    )

    assert result == "ok"
    assert len(attempts) == 3
    assert sleeps == [0.5, 1.0]


@pytest.mark.asyncio
async def test_retry_async_stops_on_non_retryable_error() -> None:
    attempts: list[int] = []
    sleeps: list[float] = []

    async def operation() -> str:
        attempts.append(1)
        raise PermanentError("do not retry")

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    with pytest.raises(PermanentError):
        await retry_async(
            operation,
            policy=RetryPolicy(max_attempts=5, base_delay=0.5, max_delay=5.0),
            sleep=sleep,
        )

    assert len(attempts) == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_retry_async_exhausts_attempts() -> None:
    attempts: list[int] = []

    async def operation() -> str:
        attempts.append(1)
        raise RetryableError("always failing")

    async def sleep(_: float) -> None:
        return None

    with pytest.raises(RetryableError):
        await retry_async(
            operation,
            policy=RetryPolicy(max_attempts=3, base_delay=0.0, max_delay=0.0),
            sleep=sleep,
        )

    assert len(attempts) == 3


@pytest.mark.asyncio
async def test_retry_async_honours_retry_after() -> None:
    class RateLimitedError(Exception):
        retryable = True
        retry_after = 2.5

    attempts: list[int] = []
    sleeps: list[float] = []

    async def operation() -> str:
        attempts.append(1)
        if len(attempts) == 1:
            raise RateLimitedError("slow down")
        return "ok"

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    result = await retry_async(
        operation,
        policy=RetryPolicy(max_attempts=2, base_delay=0.5, max_delay=5.0),
        sleep=sleep,
    )

    assert result == "ok"
    assert sleeps == [2.5]


def test_circuit_breaker_closed_open_half_open_closed() -> None:
    now = [100.0]
    breaker = CircuitBreaker(
        failure_threshold=2,
        reset_timeout=10.0,
        clock=lambda: now[0],
    )

    assert breaker.state is CircuitState.CLOSED

    breaker.before_call()
    breaker.record_failure()
    assert breaker.state is CircuitState.CLOSED

    breaker.before_call()
    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN

    with pytest.raises(CircuitOpenError):
        breaker.before_call()

    now[0] += 10.0
    assert breaker.state is CircuitState.HALF_OPEN

    breaker.before_call()
    breaker.record_success()
    assert breaker.state is CircuitState.CLOSED
    assert breaker.failure_count == 0


def test_circuit_breaker_half_open_failure_reopens() -> None:
    now = [0.0]
    breaker = CircuitBreaker(
        failure_threshold=1,
        reset_timeout=5.0,
        clock=lambda: now[0],
    )

    breaker.before_call()
    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN

    now[0] += 5.0
    assert breaker.state is CircuitState.HALF_OPEN

    breaker.before_call()
    breaker.record_failure()
    assert breaker.state is CircuitState.OPEN

    now[0] += 5.0
    assert breaker.state is CircuitState.HALF_OPEN


def test_circuit_breaker_rejects_concurrent_half_open_probe() -> None:
    now = [0.0]
    breaker = CircuitBreaker(
        failure_threshold=1,
        reset_timeout=1.0,
        clock=lambda: now[0],
    )

    breaker.before_call()
    breaker.record_failure()

    now[0] += 1.0
    breaker.before_call()

    with pytest.raises(CircuitOpenError):
        breaker.before_call()

    breaker.record_success()
    assert breaker.state is CircuitState.CLOSED


@pytest.mark.asyncio
async def test_with_timeout_raises_for_slow_coroutine() -> None:
    async def slow() -> None:
        await asyncio.sleep(1.0)

    with pytest.raises(TimeoutError):
        await with_timeout(slow(), 0.01)


@pytest.mark.asyncio
async def test_with_timeout_returns_result() -> None:
    async def quick() -> str:
        return "done"

    assert await with_timeout(quick(), 1.0) == "done"
