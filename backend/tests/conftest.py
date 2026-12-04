"""Pytest fixtures, test database setup, and mock clients. OWNER: Ali + Duaa Nadeem."""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio

from app.core.config import settings
from app.main import app


@pytest.fixture(autouse=True)
def _isolate_smtp_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure local .env SMTP credentials never trigger real emails or block registration in tests."""
    monkeypatch.setattr(settings, "SMTP_USERNAME", None)
    monkeypatch.setattr(settings, "SMTP_PASSWORD", None)
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", False)


def make_mock_db_pool(conn: AsyncMock | None = None) -> tuple[MagicMock, AsyncMock]:
    """Return an asyncpg-compatible mock (pool, conn) with working acquire/transaction."""
    mock_conn = conn or AsyncMock()
    transaction = MagicMock()
    transaction.__aenter__ = AsyncMock(return_value=None)
    transaction.__aexit__ = AsyncMock(return_value=False)
    mock_conn.transaction = MagicMock(return_value=transaction)

    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=mock_conn)
    acquire.__aexit__ = AsyncMock(return_value=False)

    pool = MagicMock()
    pool.acquire.return_value = acquire
    return pool, mock_conn


@pytest.fixture
def mock_db_pool() -> tuple[MagicMock, AsyncMock]:
    """Provide a fresh asyncpg-compatible mock pool and connection."""
    return make_mock_db_pool()


@pytest.fixture
def sample_user_record() -> dict:
    """Return a synthetic active user record matching get_current_user."""
    return {
        "id": uuid4(),
        "email": "qa-tester@codecelix.com",
        "full_name": "QA Tester",
        "role": "user",
        "is_active": True,
        "daily_lead_cap": 100,
    }


@pytest_asyncio.fixture
async def api_client() -> AsyncIterator[httpx.AsyncClient]:
    """In-process ASGI HTTP client for API contract and integration tests."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
