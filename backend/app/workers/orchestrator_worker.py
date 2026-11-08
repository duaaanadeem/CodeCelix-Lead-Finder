"""ARQ worker entrypoint for search jobs.

OWNER: Mervat Gomaa.
"""

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import init_db_pool, close_db_pool, get_db_pool


async def startup(ctx):
    """Initialize database connection when worker starts."""
    await init_db_pool()
    ctx["db_pool"] = get_db_pool()


async def shutdown(ctx):
    """Close database connection when worker stops."""
    await close_db_pool()


async def run_search_job(ctx, job_id: str):
    """Execute a search job."""
    from app.modules.search.handlers import run_search_job_handler

    await run_search_job_handler(ctx, job_id)


class WorkerSettings:
    functions = [run_search_job]

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)

    on_startup = startup
    on_shutdown = shutdown

    max_jobs = 5
    job_timeout = 3600