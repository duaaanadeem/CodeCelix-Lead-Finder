
from uuid import UUID

import asyncpg
from asyncpg.exceptions import UniqueViolationError

from app.core.arq import enqueue_search_job
from app.core.errors import AppError, NotFoundError
from app.modules.identity.quota import check_user_quota
from app.modules.search import repository
from app.modules.search.estimate import estimate_job_runtime
from app.modules.search.schemas import CreateSearchJobRequest


async def create_job(
    conn: asyncpg.Connection,
    user_id: UUID,
    request: CreateSearchJobRequest,
) -> asyncpg.Record:
    """
    Validate the request, check quota, estimate runtime,
    create a search job, and enqueue it.
    """

    # Return the existing job when the same idempotency key is reused.
    if request.idempotency_key:
        existing_job = await repository.get_job_by_idempotency_key(
            conn,
            user_id,
            request.idempotency_key,
        )

        if existing_job:
            return existing_job

    # Check the user's remaining quota.
    await check_user_quota(
        conn,
        str(user_id),
        request.lead_count,
    )

    # Create the search job.
    try:
        job = await repository.create_search_job(
            conn=conn,
            user_id=user_id,
            country=request.country,
            niche=request.niche,
            lead_count=request.lead_count,
            filters=request.filters.model_dump(),
            city_ids=request.city_ids,
            all_cities=request.all_cities,
            idempotency_key=request.idempotency_key,
        )

    except UniqueViolationError:
        if request.idempotency_key:
            existing_job = await repository.get_job_by_idempotency_key(
                conn,
                user_id,
                request.idempotency_key,
            )

            if existing_job:
                return existing_job

        raise

    except ValueError as exc:
        raise AppError(
            code="INVALID_SEARCH_REQUEST",
            message=str(exc),
        ) from exc

    # Estimate the expected search duration.
    try:
        estimate = await estimate_job_runtime(
            conn=conn,
            country=request.country,
            niche=request.niche,
            lead_count=request.lead_count,
        )

        await conn.execute(
            """
            UPDATE search_jobs
            SET estimate_minutes_p50 = $2,
                estimate_minutes_p90 = $3,
                updated_at = NOW()
            WHERE id = $1
            """,
            job["id"],
            estimate["minutes_p50"],
            estimate["minutes_p90"],
        )

        # Refresh the record so the returned job includes the estimates.
        updated_job = await repository.get_search_job(
            conn=conn,
            job_id=job["id"],
            user_id=user_id,
        )

        if updated_job is not None:
            job = updated_job

    except (asyncpg.PostgresError, ValueError, TypeError):
        # Estimation is optional and must not prevent job creation.
        pass

    # Add the job to the ARQ queue.
    try:
        await enqueue_search_job(job["id"])

    except Exception as exc:
        await repository.mark_job_enqueue_failed(
            conn=conn,
            job_id=job["id"],
            error_message=f"Failed to enqueue search job: {exc}",
        )

        raise AppError(
            code="SEARCH_QUEUE_ERROR",
            message="Search job could not be added to the processing queue.",
        ) from exc

    return job


async def get_job_history(
    conn: asyncpg.Connection,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
) -> list[asyncpg.Record]:
    """Return the user's search jobs history."""

    return await repository.get_user_search_history(
        conn=conn,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )


async def cancel_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> asyncpg.Record:
    """Request cancellation of a queued or running search job."""

    job = await repository.get_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if job is None:
        raise NotFoundError("Search job not found.")

    if job["status"] not in ("QUEUED", "RUNNING"):
        return job

    updated_job = await repository.request_job_cancellation(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if updated_job is None:
        updated_job = await repository.get_search_job(
            conn=conn,
            job_id=job_id,
            user_id=user_id,
        )

    if updated_job is None:
        raise NotFoundError("Search job not found.")

    return updated_job


async def get_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> asyncpg.Record:
    """Get a search job belonging to the current user."""

    job = await repository.get_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if job is None:
        raise NotFoundError("Search job not found.")

    return job
