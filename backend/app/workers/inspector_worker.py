"""ARQ worker entrypoint for website inspections."""

from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import close_db_pool, init_db_pool
from app.core.redis import close_redis, init_redis
from app.modules.inspection.handlers import on_inspection_requested


async def startup(ctx: dict) -> None:
    await init_db_pool()
    try:
        await init_redis()
    except BaseException:
        await close_db_pool()
        raise


async def shutdown(ctx: dict) -> None:
    try:
        await close_db_pool()
    finally:
        await close_redis()


class WorkerSettings:
    functions = [on_inspection_requested]
    queue_name = "leadfinder:inspection"
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_jobs = settings.INSPECTOR_CONCURRENT_LIMIT
    job_timeout = settings.INSPECTOR_TIMEOUT_SECONDS * 2 + 30
    on_startup = startup
    on_shutdown = shutdown
