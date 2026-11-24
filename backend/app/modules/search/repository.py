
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
    """Get a job belonging to a specific user."""

    return await conn.fetchrow(
        """
        SELECT *
        FROM search_jobs
        WHERE id = $1 AND user_id = $2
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
    """Get paginated search history for a user."""

    return await conn.fetch(
        """
        SELECT *
        FROM search_jobs
        WHERE user_id = $1
        ORDER BY created_at DESC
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
    """Request cancellation of a queued or running job."""

    return await conn.fetchrow(
        """
        UPDATE search_jobs
        SET cancel_requested = TRUE
        WHERE id = $1
          AND user_id = $2
          AND status IN ('QUEUED', 'RUNNING')
        RETURNING *
        """,
        job_id,
        user_id,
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
