
"""Search job execution handlers.

OWNER: Mervat
"""

import asyncio
import json
import logging
from time import monotonic
from uuid import UUID

from arq.connections import RedisSettings, create_pool

from app.core.config import settings
from app.core.db import get_db_pool
from app.modules.discovery.service import (
    build_default_registry,
    run_discovery_for_job,
)

from app.modules.search.progress import save_job_event
from app.modules.search.orchestrator import decide_next_step
from app.modules.search.repository import save_discovery_candidates

logger = logging.getLogger(__name__)


async def _heartbeat_loop(pool, job_id: UUID):
    """Keep the search job heartbeat updated while discovery is running."""
    while True:
        await asyncio.sleep(10)

        async with pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE search_jobs
                SET worker_heartbeat_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                  AND status = 'RUNNING'
                """,
                job_id,
            )


async def _is_job_cancelled(conn, job_id: UUID) -> bool:
    """Return whether the job has been cancelled."""
    row = await conn.fetchrow(
        """
        SELECT status, cancel_requested
        FROM search_jobs
        WHERE id = $1
        """,
        job_id,
    )
    if row is None:
        return True
    return row["status"] == "CANCELLED" or bool(row["cancel_requested"])


async def _mark_inspection_enqueue_failed(
    conn,
    job_id: UUID,
    business_id: UUID,
):
    """Mark a candidate failed if it is still waiting for inspection."""
    await conn.execute(
        """
        UPDATE job_candidates
        SET status = 'FAILED',
            reject_reason = 'INSPECTION_FAILED',
            updated_at = NOW()
        WHERE job_id = $1
          AND business_id = $2
          AND status IN ('DISCOVERED', 'QUEUED')
        """,
        job_id,
        business_id,
    )


async def _enqueue_inspection_tasks(
    pool,
    job_id: UUID,
    inspection_handoffs: list[dict],
    *,
    job_id_suffix: str | None = None,
):
    """Send inspection tasks to the dedicated ARQ queue."""
    if not inspection_handoffs:
        return

    inspection_pool = None

    try:
        inspection_pool = await create_pool(
            RedisSettings.from_dsn(settings.REDIS_URL),
            default_queue_name="leadfinder:inspection",
        )
    except Exception:
        logger.exception(
            "Could not connect to inspection queue for job %s",
            job_id,
        )

        async with pool.acquire() as conn:
            for handoff in inspection_handoffs:
                await _mark_inspection_enqueue_failed(
                    conn,
                    job_id,
                    UUID(str(handoff["business_id"])),
                )
        return

    try:
        for handoff in inspection_handoffs:
            business_id = UUID(str(handoff["business_id"]))
            arq_job_id = (
                f"inspection:{job_id}:{business_id}:{job_id_suffix}"
                if job_id_suffix
                else f"inspection:{job_id}:{business_id}"
            )

            try:
                await inspection_pool.enqueue_job(
                    "on_inspection_requested",
                    handoff,
                    _job_id=arq_job_id,
                )
            except Exception:
                logger.exception(
                    "Failed to enqueue inspection: job=%s business=%s",
                    job_id,
                    business_id,
                )

                async with pool.acquire() as conn:
                    await _mark_inspection_enqueue_failed(
                        conn,
                        job_id,
                        business_id,
                    )
    finally:
        if inspection_pool is not None:
            await inspection_pool.aclose()


async def run_search_job_handler(ctx: dict, job_id: str):
    """Run discovery and enqueue inspection tasks for a search job."""
    pool = get_db_pool()
    job_uuid = UUID(str(job_id))
    heartbeat_task = None

    try:
        async with pool.acquire() as conn:
            job = await conn.fetchrow(
                """
                UPDATE search_jobs
                SET status = 'RUNNING',
                    started_at = COALESCE(started_at, NOW()),
                    worker_heartbeat_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                  AND status = 'QUEUED'
                RETURNING *
                """,
                job_uuid,
            )

            if job is None:
                logger.info(
                    "Search job %s was not queued; skipping execution",
                    job_uuid,
                )
                return

            await save_job_event(
                conn,
                job_uuid,
                "job_started",
                {"status": "RUNNING"},
            )

        heartbeat_task = asyncio.create_task(
            _heartbeat_loop(pool, job_uuid)
        )

        async with pool.acquire() as conn:
            if await _is_job_cancelled(conn, job_uuid):
                return

            # This query assumes search_job_cities has city_id and sort_order.
            # Verify these names against the migration before running.
            city_rows = await conn.fetch(
                """
                SELECT city_id
                FROM search_job_cities
                WHERE job_id = $1
                ORDER BY sort_order
                """,
                job_uuid,
            )

        city_ids = [row["city_id"] for row in city_rows]

        last_progress_write = 0.0
        last_progress_status: str | None = None

        async def _report_discovery_progress(payload: dict) -> bool:
            nonlocal last_progress_write, last_progress_status

            now = monotonic()
            current_status = payload.get("status")
            done = payload.get("queries_executed")
            total = payload.get("total_queries")
            should_flush = (
                current_status != last_progress_status
                or (total and done == total)
                or (now - last_progress_write) >= 1.5
            )

            async with pool.acquire() as progress_conn:
                if await _is_job_cancelled(progress_conn, job_uuid):
                    return False
                if should_flush:
                    last_progress_write = now
                    last_progress_status = current_status
                    await progress_conn.execute(
                        """
                        UPDATE search_jobs
                        SET discovery_state = $2::jsonb,
                            updated_at = NOW()
                        WHERE id = $1
                          AND status = 'RUNNING'
                        """,
                        job_uuid,
                        json.dumps(payload, default=str),
                    )
            return True

        async with pool.acquire() as conn:
            report = await run_discovery_for_job(
                conn,
                job_id=job_uuid,
                country=job["country"],
                niche=job["niche"],
                city_ids=city_ids or None,
                all_cities=job["all_cities"],
                registry=build_default_registry(),
                on_progress=_report_discovery_progress,
            )

        async with pool.acquire() as conn:
            if await _is_job_cancelled(conn, job_uuid):
                return

            save_result = await save_discovery_candidates(
                conn,
                job_uuid,
                list(report.candidates),
            )

            inspection_handoffs = []

            for candidate_result in report.candidates:
                business_id_value = candidate_result.business_id

                if business_id_value is None:
                    continue

                business_id = UUID(str(business_id_value))

                if candidate_result.can_inspect:
                    await conn.execute(
                        """
                        UPDATE job_candidates
                        SET status = 'QUEUED',
                            updated_at = NOW()
                        WHERE job_id = $1
                          AND business_id = $2
                          AND status = 'DISCOVERED'
                        """,
                        job_uuid,
                        business_id,
                    )
                    inspection_handoffs.append(
                        candidate_result.inspection_handoff
                    )
                else:
                    await _mark_inspection_enqueue_failed(
                        conn,
                        job_uuid,
                        business_id,
                    )

        await _enqueue_inspection_tasks(
            pool,
            job_uuid,
            inspection_handoffs,
        )

        discovery = report.discovery

        discovery_summary = {
            "cities": city_ids,
            "candidates_found": len(report.candidates),
            "saved_candidates": save_result.get("saved", 0),
            "skipped_candidates": save_result.get("skipped", 0),
            "inspection_handoffs": len(inspection_handoffs),
            "inspectable_candidates": len(report.inspectable),
            "blocked_candidates": sum(
                1
                for candidate in report.candidates
                if not candidate.can_inspect
            ),
            "errors": [
                str(error)
                for error in discovery.errors
            ],
        }

        async with pool.acquire() as conn:
            current_job = await conn.fetchrow(
                """
                SELECT lead_count, accepted_count, candidates_seen,
                       max_candidates
                FROM search_jobs
                WHERE id = $1
                """,
                job_uuid,
            )

            decision = decide_next_step(
                lead_count=current_job["lead_count"],
                accepted_count=current_job["accepted_count"],
                candidates_seen=current_job["candidates_seen"],
                max_candidates=current_job["max_candidates"],
                discovery_exhausted=True,
            )

            decision_data = {
                "should_continue": decision.should_continue,
                "target_candidates": decision.target_candidates,
                "remaining_candidates": decision.remaining_candidates,
                "stop_reason": decision.stop_reason,
            }

            discovery_state = {
                "status": "COMPLETED",
                "summary": discovery_summary,
                "decision": decision_data,
            }

            await conn.execute(
                """
                UPDATE search_jobs
                SET discovery_state = $2::jsonb,
                    updated_at = NOW()
                WHERE id = $1
                  AND status = 'RUNNING'
                """,
                job_uuid,
                json.dumps(discovery_state, default=str),
            )

            await save_job_event(
                conn,
                job_uuid,
                "discovery_completed",
                discovery_summary,
            )

        logger.info(
            "Discovery completed for job %s; queued %s inspections",
            job_uuid,
            len(inspection_handoffs),
        )

        from app.workers.orchestrator_worker import (
            finalize_search_job_if_ready,
        )

        await finalize_search_job_if_ready(ctx, job_uuid)

    except Exception:
        logger.exception("Search job %s failed", job_uuid)

        async with pool.acquire() as conn:
            failed_job = await conn.fetchrow(
                """
                UPDATE search_jobs
                SET status = 'FAILED',
                    stop_reason = 'ERROR',
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                  AND status = 'RUNNING'
                RETURNING id
                """,
                job_uuid,
            )

            if failed_job:
                await save_job_event(
                    conn,
                    job_uuid,
                    "job_failed",
                    {"reason": "ERROR"},
                )

        raise

    finally:
        if heartbeat_task:
            heartbeat_task.cancel()

            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
