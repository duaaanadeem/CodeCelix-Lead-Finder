
"""Database queries for leads, lead_feedback, exports, user_exported_businesses. OWNER: Mervat."""

from uuid import UUID

import asyncpg


async def get_job_for_user(
    conn: asyncpg.Connection,
    job_id: UUID,
    user_id: UUID,
):
    return await conn.fetchrow(
        """
        SELECT id
        FROM search_jobs
        WHERE id = $1 AND user_id = $2
        """,
        job_id,
        user_id,
    )


async def list_job_leads(
    conn: asyncpg.Connection,
    job_id: UUID,
    *,
    limit: int = 20,
    offset: int = 0,
    hot: bool | None = None,
    chatbot: str | None = None,
    wa_type: str | None = None,
    sort: str = "created_at",
):
    sort_columns = {
        "created_at": "l.created_at DESC",
        "confidence": "l.confidence DESC NULLS LAST",
        "name": "b.name ASC",
        "hot_lead": "l.hot_lead DESC",
    }

    if sort not in sort_columns:
        raise ValueError("Invalid sort field")

    where_clause = """
        FROM leads l
        JOIN businesses b ON b.id = l.business_id
        JOIN inspections i ON i.id = l.inspection_id
        WHERE l.job_id = $1
          AND ($2::boolean IS NULL OR l.hot_lead = $2)
          AND ($3::text IS NULL OR l.chatbot_value = $3)
          AND ($4::text IS NULL OR l.wa_type = $4)
    """

    rows = await conn.fetch(
        f"""
        SELECT
            l.id,
            l.job_id,
            l.business_id,
            l.inspection_id,

            b.name AS business_name,
            b.niche,
            b.country,
            b.city,
            b.address,

            b.website_url AS website_url,
            l.has_website,

            l.wa_number_e164,
            l.wa_status,
            l.wa_type,
            i.wa_type_confidence,
            i.wa_source_url,

            l.chatbot_value,
            i.chatbot_vendor,
            i.chatbot_kind,

            l.hot_lead,
            l.confidence,
            i.evidence_uri AS evidence_url,
            i.checked_at,
            l.exported_at,
            l.created_at,

            i.phone_public AS phone,
            i.email_public AS email

        {where_clause}
        ORDER BY {sort_columns[sort]}
        LIMIT $5 OFFSET $6
        """,
        job_id,
        hot,
        chatbot,
        wa_type,
        limit,
        offset,
    )

    total = await conn.fetchval(
        f"SELECT COUNT(*) {where_clause}",
        job_id,
        hot,
        chatbot,
        wa_type,
    )

    return rows, total

async def get_lead_for_user(
    conn: asyncpg.Connection,
    lead_id: UUID,
    user_id: UUID,
):
    return await conn.fetchrow(
        """
        SELECT l.id
        FROM leads l
        JOIN search_jobs j ON j.id = l.job_id
        WHERE l.id = $1 AND j.user_id = $2
        """,
        lead_id,
        user_id,
    )


async def create_feedback(
    conn: asyncpg.Connection,
    lead_id: UUID,
    user_id: UUID,
    feedback_type: str,
    note: str | None = None,
):
    return await conn.fetchrow(
        """
        INSERT INTO lead_feedback (lead_id, user_id, type, note)
        VALUES ($1, $2, $3, $4)
        RETURNING id, lead_id, user_id, type, note, created_at
        """,
        lead_id,
        user_id,
        feedback_type,
        note,
    )
