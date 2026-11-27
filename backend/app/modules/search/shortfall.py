
"""Calculate and explain search job shortfalls.

OWNER: Mervat
"""

from uuid import UUID

import asyncpg


REASON_MESSAGES = {
    "NO_WEBSITE": "Business does not have a website.",
    "NO_WHATSAPP": "No WhatsApp number was found.",
    "WHATSAPP_PROBABLE_ONLY": "WhatsApp number was not confirmed.",
    "FILTER_CONFIRMED_ONLY": "Business did not meet confirmed WhatsApp requirements.",
    "FILTER_HAS_CHATBOT": "Business has a chatbot or chatbot status is unknown.",
    "FILTER_NOT_MANUAL": "WhatsApp number is not confirmed as manual.",
    "FILTER_WEBSITE_REQUIRED": "Business does not meet the website requirement.",
    "ALREADY_EXPORTED": "Business was already exported.",
    "DUPLICATE_WHATSAPP": "WhatsApp number already exists in this job.",
    "INSPECTION_FAILED": "Business inspection failed.",
    "TARGET_ALREADY_REACHED": "Requested number of leads was already reached.",
    "SUPPRESSED": "Business was excluded by suppression rules.",
}


async def calculate_shortfall(
    conn: asyncpg.Connection,
    job_id: UUID,
) -> dict:
    """
    Return rejection counts and an explanation for an incomplete job.
    """

    job = await conn.fetchrow(
        """
        SELECT lead_count, accepted_count
        FROM search_jobs
        WHERE id = $1
        """,
        job_id,
    )

    if job is None:
        raise ValueError(f"Search job {job_id} was not found")

    rows = await conn.fetch(
        """
        SELECT reject_reason, SUM(n)::int AS count
        FROM v_job_shortfall
        WHERE job_id = $1
        GROUP BY reject_reason
        ORDER BY count DESC
        """,
        job_id,
    )

    breakdown = {
        row["reject_reason"]: row["count"]
        for row in rows
    }

    missing_leads = max(
        0,
        job["lead_count"] - job["accepted_count"],
    )

    total_rejected = sum(breakdown.values())

    reasons = [
        REASON_MESSAGES.get(reason, reason.replace("_", " ").lower())
        for reason, count in breakdown.items()
        if count > 0
    ]

    if missing_leads == 0:
        message = "The requested number of leads was reached."
    elif reasons:
        message = (
            f"{missing_leads} lead(s) still missing. "
            + " ".join(reasons)
        )
    else:
        message = (
            f"{missing_leads} lead(s) still missing. "
            "No rejection details are available yet."
        )

    return {
        "requested": job["lead_count"],
        "accepted": job["accepted_count"],
        "missing": missing_leads,
        "total_rejected": total_rejected,
        "breakdown": breakdown,
        "message": message,
    }
