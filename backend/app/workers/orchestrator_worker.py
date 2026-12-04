
"""ARQ worker for search job orchestration.

OWNER: Mervat
"""

import asyncio
import json
import logging
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings

from app.core.config import settings
from app.core.db import init_db_pool, close_db_pool, get_db_pool
from app.core.redis import init_redis, close_redis
from app.modules.identity.quota import is_user_daily_cap_reached
from app.modules.search.progress import save_job_event
from app.modules.search.service import _purge_job_from_inspection_queue
from app.modules.search.shortfall import calculate_shortfall

logger = logging.getLogger(__name__)

UNFINISHED_CANDIDATE_STATUSES = (
    "DISCOVERED",
    "QUEUED",
    "INSPECTING",
    "INSPECTED",
)


async def finalize_search_job_if_ready(
    ctx: dict,
    job_id: UUID,
):
    """Finalize a job after discovery/inspections finish or target/daily cap is reached."""

    stop_early = False

    async with ctx["db_pool"].acquire() as conn:
        async with conn.transaction():
            job = await conn.fetchrow(
                """
                SELECT
                    user_id,
                    status,
                    lead_count,
                    accepted_count,
                    discovery_state
                FROM search_jobs
                WHERE id = $1
                FOR UPDATE
                """,
                job_id,
            )

            if job is None or job["status"] != "RUNNING":
                return

            accepted_count = job["accepted_count"]
            target_reached = accepted_count >= job["lead_count"]
            job_user_id = job["user_id"] if "user_id" in job else None
            daily_cap_reached = (
                not target_reached
                and job_user_id is not None
                and await is_user_daily_cap_reached(conn, str(job_user_id))
            )
            stop_early = target_reached or daily_cap_reached
            discovery_state = job["discovery_state"]

            if isinstance(discovery_state, str):
                discovery_state = json.loads(discovery_state)

            if not stop_early:
                if (
                    not discovery_state
                    or discovery_state.get("status") != "COMPLETED"
                ):
                    return

                remaining = await conn.fetchval(
                    """
                    SELECT COUNT(*)
                    FROM job_candidates
                    WHERE job_id = $1
                      AND status = ANY($2::text[])
                    """,
                    job_id,
                    list(UNFINISHED_CANDIDATE_STATUSES),
                )

                if remaining > 0:
                    return
            else:
                await conn.execute(
                    """
                    UPDATE job_candidates
                    SET status = 'REJECTED',
                        reject_reason = 'TARGET_ALREADY_REACHED',
                        updated_at = NOW()
                    WHERE job_id = $1
                      AND status = ANY($2::text[])
                    """,
                    job_id,
                    list(UNFINISHED_CANDIDATE_STATUSES),
                )

            final_status = "COMPLETED" if target_reached else "PARTIAL"

            if target_reached:
                stop_reason = "TARGET_REACHED"
            elif daily_cap_reached:
                stop_reason = "COST_CAP"
            else:
                stop_reason = "CANDIDATES_EXHAUSTED"

            shortfall_result = await calculate_shortfall(conn, job_id)
            shortfall_message = (
                "Daily lead limit reached for this account."
                if daily_cap_reached and not target_reached
                else shortfall_result["message"]
            )

            updated = await conn.fetchrow(
                """
                UPDATE search_jobs
                SET status = $2,
                    stop_reason = $3,
                    shortfall = $4::jsonb,
                    shortfall_message = $5,
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                  AND status = 'RUNNING'
                RETURNING id
                """,
                job_id,
                final_status,
                stop_reason,
                json.dumps(shortfall_result, default=str),
                shortfall_message,
            )

            if updated is None:
                return

            await save_job_event(
                conn,
                job_id,
                "job_completed",
                {
                    "status": final_status,
                    "stop_reason": stop_reason,
                    "shortfall": shortfall_result,
                },
            )

            logger.info(
                "Search job %s finished with status %s",
                job_id,
                final_status,
            )

    if stop_early:
        await _purge_job_from_inspection_queue(job_id)



async def process_inspection_result(
    ctx: dict,
    job_id: UUID,
    business_id: UUID,
    inspection_id: UUID | None = None,
):
    """Process a persisted inspection result and check job completion."""

    from app.modules.search.acceptance import evaluate_inspection

    async with ctx["db_pool"].acquire() as conn:
        async with conn.transaction():
            job = await conn.fetchrow(
                """
                SELECT status
                FROM search_jobs
                WHERE id = $1
                FOR UPDATE
                """,
                job_id,
            )

            if job is None or job["status"] != "RUNNING":
                return

            candidate = await conn.fetchrow(
                """
                SELECT status, inspection_id
                FROM job_candidates
                WHERE job_id = $1
                  AND business_id = $2
                FOR UPDATE
                """,
                job_id,
                business_id,
            )

            if candidate is None:
                return

            # The inspector persisted a result and published an event.
            # Move the candidate forward before evaluating acceptance.
            if candidate["status"] in ("QUEUED", "INSPECTING"):
                resolved_inspection_id = (
                    inspection_id or candidate["inspection_id"]
                )

                if resolved_inspection_id is None:
                    logger.warning(
                        "Missing inspection_id: job=%s business=%s",
                        job_id,
                        business_id,
                    )
                    return

                await conn.execute(
                    """
                    UPDATE job_candidates
                    SET status = 'INSPECTED',
                        inspection_id = $3,
                        updated_at = NOW()
                    WHERE job_id = $1
                      AND business_id = $2
                    """,
                    job_id,
                    business_id,
                    resolved_inspection_id,
                )

            elif candidate["status"] == "INSPECTED":
                resolved_inspection_id = (
                    inspection_id or candidate["inspection_id"]
                )

                if resolved_inspection_id is None:
                    logger.warning(
                        "Missing inspection_id: job=%s business=%s",
                        job_id,
                        business_id,
                    )
                    return

            else:
                # Already failed, accepted, rejected, or otherwise processed.
                return

            await evaluate_inspection(
                conn,
                job_id=job_id,
                business_id=business_id,
                inspection_id=resolved_inspection_id,
            )

    await finalize_search_job_if_ready(ctx, job_id)

async def consume_inspection_events(ctx: dict):
    """Consume inspection result notifications from Redis Pub/Sub."""

    pubsub = ctx["inspection_pubsub"]

    async for message in pubsub.listen():
        if message.get("type") != "message":
            continue

        try:
            payload = json.loads(message["data"])

            await process_inspection_result(
                ctx,
                job_id=UUID(payload["job_id"]),
                business_id=UUID(payload["business_id"]),
                inspection_id=(
                    UUID(payload["inspection_id"])
                    if payload.get("inspection_id")
                    else None
                ),
            )

        except Exception:
            logger.exception("Failed to process inspection event")



async def reconcile_inspection_results(ctx: dict):
    """Recover persisted inspection results missed by Redis Pub/Sub."""

    async with ctx["db_pool"].acquire() as conn:
        candidates = await conn.fetch(
            """
            SELECT
                jc.job_id,
                jc.business_id,
                jc.inspection_id
            FROM job_candidates jc
            JOIN search_jobs sj ON sj.id = jc.job_id
            WHERE sj.status = 'RUNNING'
              AND jc.status IN ('QUEUED', 'INSPECTING', 'INSPECTED')
              AND jc.inspection_id IS NOT NULL
            """
        )

    for candidate in candidates:
        try:
            await process_inspection_result(
                ctx,
                job_id=candidate["job_id"],
                business_id=candidate["business_id"],
                inspection_id=candidate["inspection_id"],
            )

        except Exception:
            logger.exception(
                "Failed to reconcile inspection: job=%s business=%s",
                candidate["job_id"],
                candidate["business_id"],
            )

    # Finalize jobs that finished discovery or already reached their lead target.
    async with ctx["db_pool"].acquire() as conn:
        completed_jobs = await conn.fetch(
            """
            SELECT id
            FROM search_jobs
            WHERE status = 'RUNNING'
              AND (
                  discovery_state->>'status' = 'COMPLETED'
                  OR accepted_count >= lead_count
              )
            """
        )

    for job in completed_jobs:
        try:
            await finalize_search_job_if_ready(ctx, job["id"])
        except Exception:
            logger.exception(
                "Failed to finalize search job %s",
                job["id"],
            )

async def startup(ctx: dict):
    """Initialize worker resources."""

    await init_db_pool()
    ctx["db_pool"] = get_db_pool()

    redis = await init_redis()
    pubsub = redis.pubsub()
    await pubsub.subscribe("events:business.inspected")

    ctx["inspection_pubsub"] = pubsub
    ctx["inspection_task"] = asyncio.create_task(
        consume_inspection_events(ctx)
    )


async def shutdown(ctx: dict):
    """Close worker resources."""

    task = ctx.get("inspection_task")

    if task:
        task.cancel()

        try:
            await task
        except asyncio.CancelledError:
            pass

    pubsub = ctx.get("inspection_pubsub")

    if pubsub:
        await pubsub.aclose()

    await close_redis()
    await close_db_pool()


async def run_search_job(ctx: dict, job_id: str):
    """Execute one search job."""

    from app.modules.search.handlers import run_search_job_handler

    await run_search_job_handler(ctx, job_id)


async def reap_stale_search_jobs(ctx: dict):
    """Detect search jobs with expired heartbeats."""

    from app.modules.search.reaper import reap_stale_jobs

    job_ids = await reap_stale_jobs(
        pool=ctx["db_pool"],
        stale_minutes=2,
    )

    if job_ids:
        logger.info("Reaped stale search jobs: %s", job_ids)


class WorkerSettings:
    functions = [run_search_job]

    cron_jobs = [
        cron(
            reap_stale_search_jobs,
            minute=set(range(0, 60, 2)),
            second=0,
        ),
        cron(
            reconcile_inspection_results,
            minute=set(range(0, 60)),
            second=30,
        ),
    ]

    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)

    on_startup = startup
    on_shutdown = shutdown

    max_jobs = 5
    job_timeout = 3600
