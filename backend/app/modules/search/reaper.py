
"""Detect search jobs whose workers stopped sending heartbeats.

OWNER: Mervat
"""

import asyncpg

from app.modules.search.progress import save_job_event


DEFAULT_STALE_MINUTES = 2


async def reap_stale_jobs(
    pool: asyncpg.Pool,
    stale_minutes: int = DEFAULT_STALE_MINUTES,
) -> list[str]:
    """
    Mark stale RUNNING jobs as FAILED.

    Returns the IDs of jobs that were marked as failed.
    """

    if stale_minutes < 1:
        raise ValueError("stale_minutes must be at least 1")

    async with pool.acquire() as conn:
        async with conn.transaction():
            rows = await conn.fetch(
                """
                UPDATE search_jobs
                SET status = 'FAILED',
                    stop_reason = 'ERROR',
                    error_message = 'The worker stopped sending heartbeats.',
                    finished_at = NOW(),
                    worker_heartbeat_at = NOW(),
                    updated_at = NOW()
                WHERE status = 'RUNNING'
                  AND COALESCE(discovery_state->>'status', '') <> 'COMPLETED'
                  AND (
                      worker_heartbeat_at IS NULL
                      OR worker_heartbeat_at <
                         NOW() - ($1 * INTERVAL '1 minute')
                  )
                RETURNING id
                """,
                stale_minutes,
            )

            job_ids = []

            for row in rows:
                job_id = row["id"]
                job_ids.append(str(job_id))

                await save_job_event(
                    conn,
                    job_id,
                    "job_failed",
                    {
                        "reason": "WORKER_HEARTBEAT_EXPIRED",
                        "message": (
                            "The worker stopped sending heartbeats."
                        ),
                    },
                )

            return job_ids
