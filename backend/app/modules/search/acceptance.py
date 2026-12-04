
"""Lead acceptance and rejection decisions based on inspection results.

OWNER: Mervat
"""

import json
from uuid import UUID

import asyncpg

from app.modules.identity.quota import is_user_daily_cap_reached


def _load_filters(raw_filters) -> dict:
    """Convert filters returned by asyncpg into a regular dictionary."""
    if raw_filters is None:
        return {}

    if isinstance(raw_filters, str):
        return json.loads(raw_filters)

    return dict(raw_filters)


async def _reject_candidate(
    conn: asyncpg.Connection,
    job_id: UUID,
    business_id: UUID,
    inspection_id: UUID | None,
    reason: str,
    failed: bool = False,
) -> dict:
    """Update a candidate with its rejection/failure reason."""

    status = "FAILED" if failed else "REJECTED"

    await conn.execute(
        """
        UPDATE job_candidates
        SET status = $3,
            reject_reason = $4,
            inspection_id = $5,
            updated_at = NOW()
        WHERE job_id = $1
          AND business_id = $2
        """,
        job_id,
        business_id,
        status,
        reason,
        inspection_id,
    )

    return {
        "accepted": False,
        "status": status,
        "reason": reason,
    }


async def evaluate_inspection(
    conn: asyncpg.Connection,
    job_id: UUID,
    business_id: UUID,
    inspection_id: UUID,
) -> dict:
    """
    Evaluate an inspected business against the search job filters.

    If it passes, insert it into leads.
    The database trigger updates search_jobs.accepted_count automatically.
    """

    async with conn.transaction():
        # Lock the job first to serialize acceptance decisions.
        job = await conn.fetchrow(
            """
            SELECT user_id, lead_count, accepted_count, filters, status
            FROM search_jobs
            WHERE id = $1
            FOR UPDATE
            """,
            job_id,
        )

        if job is None:
            raise ValueError(f"Search job {job_id} was not found")

        if job["status"] not in ("RUNNING", "QUEUED"):
            return {
                "accepted": False,
                "status": job["status"],
                "reason": "JOB_NOT_ACTIVE",
            }

        # Lock the candidate to prevent concurrent evaluation.
        candidate = await conn.fetchrow(
            """
            SELECT status
            FROM job_candidates
            WHERE job_id = $1
              AND business_id = $2
            FOR UPDATE
            """,
            job_id,
            business_id,
        )

        if candidate is None:
            return {
                "accepted": False,
                "status": "NOT_FOUND",
                "reason": "CANDIDATE_NOT_FOUND",
            }

        # A candidate can be evaluated after inspection is persisted.
        if candidate["status"] not in ("QUEUED", "INSPECTED"):
            return {
                "accepted": False,
                "status": candidate["status"],
                "reason": "ALREADY_PROCESSED",
            }

        if job["accepted_count"] >= job["lead_count"]:
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "TARGET_ALREADY_REACHED",
            )

        job_user_id = job["user_id"] if "user_id" in job else None
        if job_user_id is not None and await is_user_daily_cap_reached(conn, str(job_user_id)):
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "TARGET_ALREADY_REACHED",
            )

        inspection = await conn.fetchrow(
            """
            SELECT
                id,
                status,
                has_website,
                wa_number_e164,
                wa_status,
                wa_type,
                chatbot_value
            FROM inspections
            WHERE id = $1
              AND business_id = $2
            """,
            inspection_id,
            business_id,
        )

        if inspection is None:
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "INSPECTION_FAILED",
                failed=True,
            )

        if inspection["status"] == "NO_WEBSITE":
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "NO_WEBSITE",
            )

        if inspection["status"] != "OK":
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "INSPECTION_FAILED",
                failed=True,
            )

        filters = _load_filters(job["filters"])

        # Website filter
        if filters.get("website_required", False):
            if not inspection["has_website"]:
                return await _reject_candidate(
                    conn,
                    job_id,
                    business_id,
                    inspection_id,
                    "FILTER_WEBSITE_REQUIRED",
                )

        # WhatsApp availability
        if not inspection["wa_number_e164"]:
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "NO_WHATSAPP",
            )

        # Confirmed WhatsApp only
        if filters.get("whatsapp_confirmed_only", True):
            if inspection["wa_status"] != "CONFIRMED":
                return await _reject_candidate(
                    conn,
                    job_id,
                    business_id,
                    inspection_id,
                    "WHATSAPP_PROBABLE_ONLY",
                )

        # Manual WhatsApp only
        if filters.get("manual_whatsapp_only", False):
            if inspection["wa_type"] != "MANUAL":
                return await _reject_candidate(
                    conn,
                    job_id,
                    business_id,
                    inspection_id,
                    "FILTER_NOT_MANUAL",
                )

        # No chatbot only
        if filters.get("no_chatbot_only", False):
            if inspection["chatbot_value"] != "NO":
                return await _reject_candidate(
                    conn,
                    job_id,
                    business_id,
                    inspection_id,
                    "FILTER_HAS_CHATBOT",
                )

        # Avoid adding the same WhatsApp number twice to this job.
        duplicate = await conn.fetchval(
            """
            SELECT EXISTS (
                SELECT 1
                FROM leads
                WHERE job_id = $1
                  AND wa_number_e164 = $2
            )
            """,
            job_id,
            inspection["wa_number_e164"],
        )

        if duplicate:
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "DUPLICATE_WHATSAPP",
            )

        # Use a savepoint to handle unique conflicts safely.
        try:
            async with conn.transaction():
                await conn.execute(
                    """
                    INSERT INTO leads (job_id, business_id, inspection_id)
                    VALUES ($1, $2, $3)
                    """,
                    job_id,
                    business_id,
                    inspection_id,
                )

        except asyncpg.UniqueViolationError:
            return await _reject_candidate(
                conn,
                job_id,
                business_id,
                inspection_id,
                "DUPLICATE_WHATSAPP",
            )

        await conn.execute(
            """
            UPDATE job_candidates
            SET status = 'ACCEPTED',
                inspection_id = $3,
                reject_reason = NULL,
                updated_at = NOW()
            WHERE job_id = $1
              AND business_id = $2
            """,
            job_id,
            business_id,
            inspection_id,
        )

        return {
            "accepted": True,
            "status": "ACCEPTED",
            "reason": None,
        }
