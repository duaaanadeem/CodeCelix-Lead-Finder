"""Application limits and configurations cached from the app_limits table.

OWNER: Muhammad Ali (Database & Auth)
"""

import json
import time
from typing import Any
import asyncpg
from app.core.db import get_db_pool

_cache: dict[str, str] = {}
_last_fetch: float = 0
CACHE_TTL_SECONDS = 300  # 5 minutes


def _normalize_limit_value(raw: Any) -> str:
    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
            return str(decoded)
        except (ValueError, TypeError):
            return raw
    return str(raw)


async def get_app_limits(conn: asyncpg.Connection | None = None) -> dict[str, str]:
    """Retrieve all limits from app_limits with in-memory caching."""
    global _cache, _last_fetch
    now = time.time()
    if _cache and (now - _last_fetch < CACHE_TTL_SECONDS):
        return _cache

    query = "select key, value from app_limits"
    if conn is not None:
        rows = await conn.fetch(query)
    else:
        pool = get_db_pool()
        async with pool.acquire() as c:
            rows = await c.fetch(query)

    _cache = {r["key"]: _normalize_limit_value(r["value"]) for r in rows}
    _last_fetch = now
    return _cache


async def get_limit(key: str, default: Any = None, conn: asyncpg.Connection | None = None) -> Any:
    """Retrieve a single limit value by key, cast appropriately."""
    limits = await get_app_limits(conn=conn)
    val = limits.get(key)
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    try:
        if val.isdigit():
            return int(val)
        return float(val) if "." in val else val
    except ValueError:
        return val


def invalidate_limits_cache() -> None:
    """Invalidate limits cache so subsequent calls re-fetch from database."""
    global _cache, _last_fetch
    _cache = {}
    _last_fetch = 0
