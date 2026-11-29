
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings

from app.core.config import settings


async def enqueue_search_job(
    job_id: UUID,
    *,
    suffix: str | None = None,
) -> None:
    """Add a search job to the ARQ queue."""

    redis_pool = await create_pool(
        RedisSettings.from_dsn(settings.REDIS_URL)
    )
    arq_job_id = f"search:{job_id}:{suffix}" if suffix else f"search:{job_id}"

    try:
        await redis_pool.enqueue_job(
            "run_search_job",
            str(job_id),
            _job_id=arq_job_id,
        )
    finally:
        await redis_pool.close()
