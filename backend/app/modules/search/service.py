
import json
import time
from uuid import UUID

import asyncpg
from asyncpg.exceptions import UniqueViolationError
from arq.connections import RedisSettings, create_pool

from app.core.arq import enqueue_search_job
from app.core.config import settings
from app.core.errors import AppError, NotFoundError
from app.modules.identity.quota import check_user_quota
from app.modules.search import progress, repository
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
    """Cancel a queued or running search job immediately."""

    job = await repository.get_search_job(
        conn,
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

    if updated_job is not None:
        await progress.save_job_event(
            conn,
            job_id,
            "job_cancelled",
            {"status": "CANCELLED", "stop_reason": "CANCELLED"},
        )

    refreshed = await repository.get_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if refreshed is None:
        raise NotFoundError("Search job not found.")

    return refreshed


async def resume_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> asyncpg.Record:
    """Resume a cancelled or failed search job from where it stopped."""

    job = await repository.get_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if job is None:
        raise NotFoundError("Search job not found.")

    if job["status"] in ("QUEUED", "RUNNING"):
        return job

    if job["status"] not in ("CANCELLED", "FAILED"):
        raise AppError(
            code="JOB_NOT_RESUMABLE",
            message="Only cancelled or failed search jobs can be resumed.",
            status_code=409,
        )

    raw_state = job.get("discovery_state")
    if isinstance(raw_state, str):
        try:
            discovery_state = json.loads(raw_state)
        except ValueError:
            discovery_state = {}
    elif isinstance(raw_state, dict):
        discovery_state = raw_state
    else:
        discovery_state = {}

    discovery_done = discovery_state.get("status") == "COMPLETED"
    nonce = f"r{int(time.time() * 1000)}"

    if discovery_done:
        resumable = await repository.get_resumable_candidates(conn, job_id)
        if resumable:
            await repository.resume_search_job(
                conn=conn,
                job_id=job_id,
                user_id=user_id,
                next_status="RUNNING",
            )
            inspection_pool = await create_pool(
                RedisSettings.from_dsn(settings.REDIS_URL),
                default_queue_name="leadfinder:inspection",
            )
            try:
                for row in resumable:
                    business_id = str(row["business_id"])
                    handoff = {
                        "job_id": str(job_id),
                        "business_id": business_id,
                        "name": row["name"],
                        "website_url": row["website_url"],
                        "phone_e164": row["phone_e164"],
                        "country": row["country"].strip() if isinstance(row["country"], str) else row["country"],
                        "city": row["city"],
                        "niche": row["niche"],
                        "source": row["source"],
                        "discovered_links": [],
                    }
                    await inspection_pool.enqueue_job(
                        "on_inspection_requested",
                        handoff,
                        _job_id=f"inspection:{job_id}:{business_id}:{nonce}",
                    )
            finally:
                await inspection_pool.aclose()

            await progress.save_job_event(
                conn,
                job_id,
                "job_resumed",
                {"status": "RUNNING", "resumed_candidates": len(resumable)},
            )
            refreshed = await repository.get_search_job(conn, job_id, user_id)
            if refreshed is None:
                raise NotFoundError("Search job not found.")
            return refreshed

    await repository.resume_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
        next_status="QUEUED",
    )
    await enqueue_search_job(job_id, suffix=nonce)
    await progress.save_job_event(
        conn,
        job_id,
        "job_resumed",
        {"status": "QUEUED"},
    )
    refreshed = await repository.get_search_job(conn, job_id, user_id)
    if refreshed is None:
        raise NotFoundError("Search job not found.")
    return refreshed


async def delete_job(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
) -> None:
    """Delete a stopped search job belonging to the current user."""

    job = await repository.get_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )

    if job is None:
        raise NotFoundError("Search job not found.")

    if job["status"] in ("QUEUED", "RUNNING"):
        raise AppError(
            code="JOB_STILL_ACTIVE",
            message="Cancel the search before deleting it.",
            status_code=409,
        )

    deleted = await repository.delete_search_job(
        conn=conn,
        job_id=job_id,
        user_id=user_id,
    )
    if not deleted:
        raise AppError(
            code="JOB_DELETE_FAILED",
            message="Could not delete search job.",
            status_code=409,
        )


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
