"""Redis token bucket rate limiter for provider APIs and per-domain crawling.

OWNER: Muhammad Ali (Database & Auth)
"""

import time
from app.core.redis import get_redis


async def acquire_token(
    key: str,
    rate_per_sec: float = 1.0,
    burst_capacity: int = 2,
) -> bool:
    """Acquire a token from a token-bucket in Redis. Returns True if allowed."""
    try:
        r = get_redis()
        now = time.time()
        bucket_key = f"rate_limit:{key}"

        # Lightweight sliding/bucket check
        pipe = r.pipeline()
        pipe.zremrangebyscore(bucket_key, 0, now - (1.0 / rate_per_sec))
        pipe.zcard(bucket_key)
        pipe.zadd(bucket_key, {str(now): now})
        pipe.expire(bucket_key, int(1.0 / rate_per_sec) + 10)
        _, count, _, _ = await pipe.execute()

        return count < burst_capacity
    except Exception:
        # Fail-open in dev or if Redis is unreachable
        return True
