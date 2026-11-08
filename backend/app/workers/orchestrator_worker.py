
"""ARQ worker for search job orchestration.

OWNER: Mervat
"""

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import (
    init_db_pool,
    close_db_pool,
    get_db_pool,
)


async def startup(ctx: dict):
    """Initialize database resources when the worker starts."""

    await init_db_pool()
    ctx["db_pool"] = get_db_pool()


async def shutdown(ctx: dict):
    """Close database resources when the worker stops."""

    await close_db_pool()


async def run_search_job(ctx: dict, job_id: str):
    """Execute one search job."""

    from app.modules.search.handlers import run_search_job_handler

    await run_search_job_handler(ctx, job_id)


async def reap_stale_search_jobs(ctx: dict):
    """Periodically detect search jobs with expired heartbeats."""

    from app.modules.search.reaper import reap_stale_jobs

    job_ids = await reap_stale_jobs(
        pool=ctx["db_pool"],
        stale_minutes=2,
    )

    if job_ids:
        print(f"Reaped stale search jobs: {job_ids}")


class WorkerSettings:
    functions = [run_search_job]

    cron_jobs = [
        cron(
            reap_stale_search_jobs,
            minute={0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22,
                    24, 26, 28, 30, 32, 34, 36, 38, 40, 42,
                    44, 46, 48, 50, 52, 54, 56, 58},
            second=0,
        ),
    ]

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)

    on_startup = startup
    on_shutdown = shutdown

    max_jobs = 5
    job_timeout = 3600
