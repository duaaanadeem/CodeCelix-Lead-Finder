"""Asyncpg database connection pool and transaction management.

OWNER: Muhammad Ali (Database & Auth)
"""

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator
import asyncpg
from app.core.config import settings

_pool: asyncpg.Pool | None = None


async def init_db_pool() -> asyncpg.Pool:
    """Initialize the global asyncpg connection pool."""
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            dsn=settings.DATABASE_URL,
            min_size=settings.DB_POOL_MIN_SIZE,
            max_size=settings.DB_POOL_MAX_SIZE,
            command_timeout=60,
        )
    return _pool


async def close_db_pool() -> None:
    """Close the global asyncpg connection pool."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_db_pool() -> asyncpg.Pool:
    """Get the active database pool or raise if uninitialized."""
    if _pool is None:
        raise RuntimeError("Database pool has not been initialized. Call init_db_pool() first.")
    return _pool


@asynccontextmanager
async def transaction() -> AsyncGenerator[asyncpg.Connection, None]:
    """Provide a connection within a managed database transaction."""
    pool = get_db_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            yield conn


async def check_db_health() -> bool:
    """Execute a lightweight query to confirm database health."""
    try:
        pool = get_db_pool()
        async with pool.acquire() as conn:
            val = await conn.fetchval("SELECT 1")
            return val == 1
    except Exception:
        return False
