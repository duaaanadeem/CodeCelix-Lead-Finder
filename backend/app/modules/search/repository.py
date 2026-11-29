
import json
from typing import Any
from uuid import UUID

import asyncpg



async def create_search_job(
    conn: asyncpg.Connection,
    user_id: UUID,
    country: str,
    niche: str,
    lead_count: int,
    filters: dict[str, Any],
    city_ids: list[int],
    all_cities: bool,
    idempotency_key: str | None = None,
) -> asyncpg.Record:
    """
    Create a search job and attach its cities in one transaction.
    """

    if not all_cities and not city_ids:
        raise ValueError("Select at least one city or enable all_cities.")

    async with conn.transaction():

        job = await conn.fetchrow(
            """
            INSERT INTO search_jobs (
                user_id,
                country,
                niche,
                lead_count,
                all_cities,
                filters,
                idempotency_key
            )
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7)
            RETURNING *
            """,
            user_id,
            country.upper(),
            niche.upper(),
            lead_count,
            all_cities,
            json.dumps(filters),
            idempotency_key,
        )

        job_id = job["id"]

        if all_cities:
            result = await conn.execute(
                """
                INSERT INTO search_job_cities (
                    job_id,
                    city_id,
                    country,
                    sort_order
                )
                SELECT
                    $1,
                    geoname_id,
                    country,
                    ROW_NUMBER() OVER (
                        ORDER BY population DESC NULLS LAST, name
                    ) - 1
                FROM cities
                WHERE country = $2
                """,
                job_id,
                country.upper(),
            )

        else:
            unique_city_ids = list(dict.fromkeys(city_ids))

            valid_count = await conn.fetchval(
                """
                SELECT COUNT(*)
                FROM cities
                WHERE country = $1
                AND geoname_id = ANY($2::bigint[])
                """,
                country.upper(),
                unique_city_ids,
            )

            if valid_count != len(unique_city_ids):
                raise ValueError(
                    "One or more selected cities do not belong to this country."
                )

            await conn.execute(
                """
                INSERT INTO search_job_cities (
                    job_id,
                    city_id,
                    country,
                    sort_order
                )
                SELECT
                    $1,
                    city_id,
                    $2,
                    position - 1
                FROM UNNEST($3::bigint[]) WITH ORDINALITY
                    AS selected_cities(city_id, position)
                """,
                job_id,
                country.upper(),
                unique_city_ids,
            )

        return job


async def get_search_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> asyncpg.Record | None:
    """Get a job belonging to a specific user with candidate queue counts."""

    return await conn.fetchrow(
        """
        SELECT
            sj.*,
            COALESCE(jc.queued_count, 0)::int AS queued_count,
            COALESCE(jc.inspecting_count, 0)::int AS inspecting_count,
            COALESCE(jc.inspected_count, 0)::int AS inspected_count,
            COALESCE(jc.rejected_count, 0)::int AS rejected_count,
            COALESCE(jc.failed_count, 0)::int AS failed_count
        FROM search_jobs sj
        LEFT JOIN (
            SELECT
                job_id,
                COUNT(*) FILTER (WHERE status IN ('DISCOVERED', 'QUEUED')) AS queued_count,
                COUNT(*) FILTER (WHERE status = 'INSPECTING') AS inspecting_count,
                COUNT(*) FILTER (WHERE status IN ('INSPECTED', 'ACCEPTED', 'REJECTED', 'FAILED')) AS inspected_count,
                COUNT(*) FILTER (WHERE status = 'REJECTED') AS rejected_count,
                COUNT(*) FILTER (WHERE status = 'FAILED') AS failed_count
            FROM job_candidates
            WHERE job_id = $1
            GROUP BY job_id
        ) jc ON jc.job_id = sj.id
        WHERE sj.id = $1 AND sj.user_id = $2
        """,
        job_id,
        user_id,
    )


async def get_job_by_idempotency_key(
    conn: asyncpg.Connection,
    user_id: UUID,
    idempotency_key: str,
) -> asyncpg.Record | None:
    """Find an existing job created with the same idempotency key."""

    return await conn.fetchrow(
        """
        SELECT *
        FROM search_jobs
        WHERE user_id = $1
          AND idempotency_key = $2
        """,
        user_id,
        idempotency_key,
    )


async def get_user_search_history(
    conn: asyncpg.Connection,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> list[asyncpg.Record]:
    """Get paginated search history for a user with candidate queue counts."""

    return await conn.fetch(
        """
        SELECT
            sj.*,
            COALESCE(jc.queued_count, 0)::int AS queued_count,
            COALESCE(jc.inspecting_count, 0)::int AS inspecting_count,
            COALESCE(jc.inspected_count, 0)::int AS inspected_count,
            COALESCE(jc.rejected_count, 0)::int AS rejected_count,
            COALESCE(jc.failed_count, 0)::int AS failed_count
        FROM search_jobs sj
        LEFT JOIN (
            SELECT
                job_id,
                COUNT(*) FILTER (WHERE status IN ('DISCOVERED', 'QUEUED')) AS queued_count,
                COUNT(*) FILTER (WHERE status = 'INSPECTING') AS inspecting_count,
                COUNT(*) FILTER (WHERE status IN ('INSPECTED', 'ACCEPTED', 'REJECTED', 'FAILED')) AS inspected_count,
                COUNT(*) FILTER (WHERE status = 'REJECTED') AS rejected_count,
                COUNT(*) FILTER (WHERE status = 'FAILED') AS failed_count
            FROM job_candidates
            GROUP BY job_id
        ) jc ON jc.job_id = sj.id
        WHERE sj.user_id = $1
        ORDER BY sj.created_at DESC
        LIMIT $2 OFFSET $3
        """,
        user_id,
        limit,
        offset,
    )


async def request_job_cancellation(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> asyncpg.Record | None:
    """Immediately cancel a queued or running search job."""

    return await conn.fetchrow(
        """
        UPDATE search_jobs
        SET status = 'CANCELLED',
            stop_reason = 'CANCELLED',
            cancel_requested = TRUE,
            finished_at = NOW(),
            updated_at = NOW()
        WHERE id = $1
          AND user_id = $2
          AND status IN ('QUEUED', 'RUNNING')
        RETURNING *
        """,
        job_id,
        user_id,
    )


async def resume_search_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
    next_status: str,
) -> asyncpg.Record | None:
    """Reactivate a stopped (CANCELLED or FAILED) search job."""

    return await conn.fetchrow(
        """
        UPDATE search_jobs
        SET status = $3,
            stop_reason = NULL,
            error_message = NULL,
            cancel_requested = FALSE,
            finished_at = NULL,
            worker_heartbeat_at = NOW(),
            updated_at = NOW()
        WHERE id = $1
          AND user_id = $2
          AND status IN ('CANCELLED', 'FAILED')
        RETURNING *
        """,
        job_id,
        user_id,
        next_status,
    )


async def get_resumable_candidates(
    conn: asyncpg.Connection,
    job_id: UUID,
) -> list[asyncpg.Record]:
    """Re-queue uncompleted or failed candidates and return business handoff info."""

    return await conn.fetch(
        """
        WITH reset_candidates AS (
            UPDATE job_candidates
            SET status = 'QUEUED',
                inspection_id = NULL,
                last_error = NULL,
                reject_reason = NULL,
                updated_at = NOW()
            WHERE job_id = $1
              AND status IN ('DISCOVERED', 'QUEUED', 'INSPECTING', 'FAILED')
            RETURNING business_id
        )
        SELECT
            b.id AS business_id,
            b.name,
            b.website_url,
            b.phone_e164,
            b.country,
            b.city,
            b.niche,
            b.source
        FROM reset_candidates rc
        JOIN businesses b ON b.id = rc.business_id
        """,
        job_id,
    )


async def delete_search_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> bool:
    """Delete a stopped search job belonging to the user."""

    deleted_id = await conn.fetchval(
        """
        DELETE FROM search_jobs
        WHERE id = $1
          AND user_id = $2
          AND status IN ('CANCELLED', 'COMPLETED', 'PARTIAL', 'FAILED')
        RETURNING id
        """,
        job_id,
        user_id,
    )
    return deleted_id is not None


async def get_job_activity_candidates(
    conn: asyncpg.Connection,
    job_id: UUID,
    limit: int = 50,
) -> list[asyncpg.Record]:
    """Return latest per-business inspection activity for a job."""

    return await conn.fetch(
        """
        SELECT
            jc.business_id,
            b.name,
            b.website_url,
            jc.status,
            jc.attempts,
            jc.reject_reason,
            jc.last_error,
            i.wa_status,
            i.wa_type,
            i.chatbot_value,
            jc.updated_at
        FROM job_candidates jc
        JOIN businesses b ON b.id = jc.business_id
        LEFT JOIN inspections i ON i.id = jc.inspection_id
        WHERE jc.job_id = $1
        ORDER BY
            CASE jc.status
                WHEN 'INSPECTING' THEN 0
                WHEN 'ACCEPTED' THEN 1
                WHEN 'FAILED' THEN 2
                WHEN 'REJECTED' THEN 3
                WHEN 'INSPECTED' THEN 4
                ELSE 5
            END,
            jc.updated_at DESC
        LIMIT $2
        """,
        job_id,
        limit,
    )


async def get_recent_job_events(
    conn: asyncpg.Connection,
    job_id: UUID,
    limit: int = 25,
) -> list[asyncpg.Record]:
    """Return recent job events in reverse chronological order."""

    return await conn.fetch(
        """
        SELECT id, type, payload, created_at
        FROM job_events
        WHERE job_id = $1
        ORDER BY id DESC
        LIMIT $2
        """,
        job_id,
        limit,
    )


async def mark_job_enqueue_failed(
    conn: asyncpg.Connection,
    job_id: UUID,
    error_message: str,
) -> asyncpg.Record | None:
    """Mark a job as failed when it cannot be queued."""

    return await conn.fetchrow(
        """
        UPDATE search_jobs
        SET status = 'FAILED',
            stop_reason = 'ERROR',
            error_message = $2,
            finished_at = NOW(),
            updated_at = NOW()
        WHERE id = $1
          AND status = 'QUEUED'
        RETURNING *
        """,
        job_id,
        error_message,
    )


async def save_discovery_candidates(
    conn: asyncpg.Connection,
    job_id: UUID,
    candidates: list,
) -> dict[str, int]:
    """
    Link Discovery-persisted businesses to a search job.

    Discovery owns business persistence.
    Search only inserts job_candidates using returned business IDs.
    """

    saved = 0
    skipped = 0

    async with conn.transaction():
        job = await conn.fetchrow(
            """
            SELECT user_id, filters
            FROM search_jobs
            WHERE id = $1
            """,
            job_id,
        )

        if job is None:
            raise ValueError(f"Search job {job_id} not found.")

        filters = job["filters"] or {}
        if isinstance(filters, str):
            filters = json.loads(filters)

        exported_business_ids = set()

        if filters.get("exclude_previously_exported", True):
            exported_rows = await conn.fetch(
                """
                SELECT business_id
                FROM user_exported_businesses
                WHERE user_id = $1
                """,
                job["user_id"],
            )

            exported_business_ids = {
                row["business_id"] for row in exported_rows
            }

        for result in candidates:
            business_id = result.business_id

            if business_id is None:
                skipped += 1
                continue

            business_id = UUID(str(business_id))

            if business_id in exported_business_ids:
                skipped += 1
                continue

            candidate = result.candidate

            insert_result = await conn.execute(
                """
                INSERT INTO job_candidates (
                    job_id,
                    business_id,
                    city_id,
                    status
                )
                VALUES ($1, $2, $3, 'DISCOVERED')
                ON CONFLICT (job_id, business_id) DO NOTHING
                """,
                job_id,
                business_id,
                candidate.city_geoname_id,
            )

            if insert_result.endswith("1"):
                saved += 1
            else:
                skipped += 1

    return {
        "saved": saved,
        "skipped": skipped,
    }
