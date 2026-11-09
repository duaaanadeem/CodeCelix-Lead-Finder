"""Redis connection and connection pool management.

OWNER: Muhammad Ali (Database & Auth)
"""

from redis.asyncio import Redis, from_url
from app.core.config import settings

_redis: Redis | None = None


async def init_redis() -> Redis:
    """Initialize the global Redis connection client."""
    global _redis
    if _redis is None:
        _redis = from_url(settings.REDIS_URL, decode_responses=True)
    return _redis


async def close_redis() -> None:
    """Close the Redis client connection."""
    global _redis
    if _redis is not None:
        await _redis.close()
        _redis = None


def get_redis() -> Redis:
    """Get the active Redis client (lazily initialized if not already started)."""
    global _redis
    if _redis is None:
        _redis = from_url(settings.REDIS_URL, decode_responses=True)
    return _redis
