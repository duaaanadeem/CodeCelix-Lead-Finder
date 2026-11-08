
from uuid import UUID

import asyncpg

from app.modules.results import repository
from app.modules.results.schemas import LeadFeedbackRequest


async def list_leads(
    conn: asyncpg.Connection,
    *,
    job_id: UUID,
    user_id: UUID,
    limit: int = 20,
    offset: int = 0,
    hot: bool | None = None,
    chatbot: str | None = None,
    wa_type: str | None = None,
    sort: str = "created_at",
):
    job = await repository.get_job_for_user(
        conn, job_id, user_id
    )

    if job is None:
        raise LookupError("Search job not found")

    rows, total = await repository.list_job_leads(
        conn,
        job_id,
        limit=limit,
        offset=offset,
        hot=hot,
        chatbot=chatbot,
        wa_type=wa_type,
        sort=sort,
    )

    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
    }


async def submit_feedback(
    conn: asyncpg.Connection,
    *,
    lead_id: UUID,
    user_id: UUID,
    request: LeadFeedbackRequest,
):
    lead = await repository.get_lead_for_user(
        conn, lead_id, user_id
    )

    if lead is None:
        raise LookupError("Lead not found")

    try:
        feedback = await repository.create_feedback(
            conn,
            lead_id,
            user_id,
            request.type,
            request.note,
        )
    except asyncpg.UniqueViolationError:
        raise ValueError("You already submitted this feedback")

    return dict(feedback)
