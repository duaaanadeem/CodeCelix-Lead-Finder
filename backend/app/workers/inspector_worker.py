"""ARQ worker entrypoint for website inspections."""

from arq.connections import RedisSettings

from app.core.config import settings
from app.modules.inspection.handlers import on_inspection_requested


class WorkerSettings:
    functions = [on_inspection_requested]
    queue_name = "leadfinder:inspection"
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_jobs = settings.INSPECTOR_CONCURRENT_LIMIT
    job_timeout = settings.INSPECTOR_TIMEOUT_SECONDS + 30
