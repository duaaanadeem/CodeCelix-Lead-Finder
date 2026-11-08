
"""Search job execution handlers.

OWNER: Mervat Gomaa.
"""

import asyncio
import json
import logging
from uuid import UUID

from app.modules.discovery.service import (
    run_discovery,
    build_default_registry,
)
from app.modules.search.orchestrator import decide_next_step
from app.modules.search.progress import save_job_event
from app.modules.search.repository import save_discovery_candidates
from app.modules.search.shortfall import calculate_shortfall


logger = logging.getLogger(__name__)


async def _heartbeat_loop(pool, job_id: UUID):
    """Keep worker heartbeat updated while discovery is running."""

    while True:
        await asyncio.sleep(10)

        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE search_jobs
                    SET worker_heartbeat_at = NOW(),
                        updated_at = NOW()
                    WHERE id = $1 AND status = 'RUNNING'
                    """,
                    job_id,
                )

        except Exception:
            logger.exception(
                "Heartbeat update failed for job %s",
                job_id,
            )


async def run_search_job_handler(ctx, job_id: str):
    """Run discovery for a queued search job and record its progress."""

    pool = ctx["db_pool"]
    job_uuid = UUID(job_id)

    async with pool.acquire() as conn:
        job = await conn.fetchrow(
            """
            UPDATE search_jobs
            SET status = 'RUNNING',
                started_at = COALESCE(started_at, NOW()),
                worker_heartbeat_at = NOW(),
                updated_at = NOW()
            WHERE id = $1 AND status = 'QUEUED'
            RETURNING *
            """,
            job_uuid,
        )

        if job is None:
            logger.info(
                "Search job %s is not queued; skipping.",
                job_id,
            )
            return

        await save_job_event(
            conn,
            job_uuid,
            "job_started",
            {"job_id": job_id, "status": "RUNNING"},
        )

        heartbeat_task = asyncio.create_task(
            _heartbeat_loop(pool, job_uuid)
        )

        try:
            cancel_requested = await conn.fetchval(
                """
                SELECT cancel_requested
                FROM search_jobs
                WHERE id = $1
                """,
                job_uuid,
            )

            if cancel_requested:
                await _cancel_job(conn, job_uuid)
                return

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

            registry = build_default_registry()

            report = await run_discovery(
                conn,
                country=job["country"],
                niche=job["niche"],
                city_ids=city_ids or None,
                all_cities=job["all_cities"],
                registry=registry,
            )

            # Check cancellation again after discovery.
            cancel_requested = await conn.fetchval(
                """
                SELECT cancel_requested
                FROM search_jobs
                WHERE id = $1
                """,
                job_uuid,
            )

            if cancel_requested:
                await _cancel_job(conn, job_uuid)
                return

            saved_counts = await save_discovery_candidates(
                conn,
                job_uuid,
                report.candidates,
            )

            saved = saved_counts["saved"]
            skipped = saved_counts["skipped"]

            stats = (
                report.stats.model_dump()
                if hasattr(report.stats, "model_dump")
                else report.stats
            )

            discovery_summary = {
                "queries": report.queries,
                "stats": stats,
                "discovered_candidates": len(report.candidates),
                "saved_candidates": saved,
                "skipped_candidates": skipped,
                "errors": report.errors,
            }

            # Decide whether discovery should continue.
            # The current discovery service performs one discovery run,
            # so discovery_exhausted is true when that run is complete.
            decision = decide_next_step(
                lead_count=job["lead_count"],
                accepted_count=job["accepted_count"],
                candidates_seen=job["candidates_seen"] + saved,
                max_candidates=job["max_candidates"],
                discovery_exhausted=True,
            )

            # Calculate the current shortfall from the database view.
            shortfall_result = await calculate_shortfall(
                conn,
                job_uuid,
            )

            discovery_summary["orchestration"] = {
                "should_continue": decision.should_continue,
                "target_candidates": decision.target_candidates,
                "remaining_candidates": decision.remaining_candidates,
                "stop_reason": decision.stop_reason,
            }

            # Inspection handoff is not integrated yet.
            # Therefore discovered candidates cannot be accepted as leads.
            final_status = "PARTIAL"
            stop_reason = decision.stop_reason or "CANDIDATES_EXHAUSTED"

            await conn.execute(
                """
                UPDATE search_jobs
                SET status = $2,
                    stop_reason = $3,
                    discovery_state = $4::jsonb,
                    shortfall = $5::jsonb,
                    shortfall_message = $6,
                    finished_at = NOW(),
                    worker_heartbeat_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                """,
                job_uuid,
                final_status,
                stop_reason,
                json.dumps(discovery_summary, default=str),
                json.dumps(shortfall_result, default=str),
                shortfall_result["message"],
            )

            await save_job_event(
                conn,
                job_uuid,
                "discovery_completed",
                discovery_summary,
            )

            await save_job_event(
                conn,
                job_uuid,
                "job_completed",
                {
                    "status": final_status,
                    "stop_reason": stop_reason,
                    "shortfall": shortfall_result,
                },
            )

        except Exception as exc:
            logger.exception(
                "Search job %s failed",
                job_id,
            )

            await conn.execute(
                """
                UPDATE search_jobs
                SET status = 'FAILED',
                    stop_reason = 'ERROR',
                    error_message = $2,
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = $1
                """,
                job_uuid,
                str(exc)[:2000],
            )

            await save_job_event(
                conn,
                job_uuid,
                "job_failed",
                {"error": str(exc)},
            )

        finally:
            heartbeat_task.cancel()

            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass


async def _cancel_job(conn, job_id: UUID):
    """Mark a running job as cancelled."""

    await conn.execute(
        """
        UPDATE search_jobs
        SET status = 'CANCELLED',
            stop_reason = 'CANCELLED',
            finished_at = NOW(),
            updated_at = NOW()
        WHERE id = $1
        """,
        job_id,
    )

    await save_job_event(
        conn,
        job_id,
        "job_cancelled",
        {"status": "CANCELLED"},
    )
