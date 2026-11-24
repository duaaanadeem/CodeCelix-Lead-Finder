
"""Search job leads and export endpoints.

OWNER: Mervat Gomaa.
"""

import json
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.core.deps import get_current_user, get_db
from app.modules.results import export as export_service
from app.modules.results import service
from app.modules.results.schemas import (
    LeadFeedbackRequest,
    LeadFeedbackResponse,
    LeadListResponse,
)


router = APIRouter(tags=["Results"])


@router.get("/v1/search-jobs/{job_id}/export")
async def export_search_job(
    job_id: UUID,
    format: Literal["csv", "xlsx"] = Query(default="csv"),
    hot: bool | None = None,
    chatbot: Literal["YES", "NO", "UNKNOWN"] | None = None,
    wa_type: Literal["MANUAL", "AUTOMATED", "UNKNOWN"] | None = None,
    sort: Literal[
        "created_at", "confidence", "name", "hot_lead"
    ] = "created_at",
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user_id = UUID(str(current_user["id"]))

    job = await conn.fetchval(
        """
        SELECT id
        FROM search_jobs
        WHERE id = $1 AND user_id = $2
        """,
        job_id,
        user_id,
    )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Search job not found",
        )

    sort_columns = {
        "created_at": "l.created_at DESC",
        "confidence": "l.confidence DESC NULLS LAST",
        "name": "b.name ASC",
        "hot_lead": "l.hot_lead DESC",
    }

    filters = {
        "hot": hot,
        "chatbot": chatbot,
        "wa_type": wa_type,
        "sort": sort,
    }

    query = f"""
        SELECT
            b.id AS business_id,
            b.name,
            b.website_url,
            b.address,
            b.city,
            b.country,
            b.niche,
            l.wa_number_e164,
            l.wa_status,
            l.wa_type,
            l.chatbot_value,
            l.has_website,
            l.confidence,
            l.hot_lead,
            l.created_at
        FROM leads l
        JOIN businesses b ON b.id = l.business_id
        WHERE l.job_id = $1
          AND ($2::boolean IS NULL OR l.hot_lead = $2)
          AND ($3::text IS NULL OR l.chatbot_value = $3)
          AND ($4::text IS NULL OR l.wa_type = $4)
        ORDER BY {sort_columns[sort]}
    """

    records = await conn.fetch(
        query,
        job_id,
        hot,
        chatbot,
        wa_type,
    )

    rows = [dict(record) for record in records]

    if format == "csv":
        content = export_service.create_csv(rows)
        media_type = "text/csv; charset=utf-8"
    else:
        content = export_service.create_xlsx(rows)
        media_type = (
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )

    await conn.execute(
        """
        INSERT INTO exports (job_id, user_id, format, row_count, filters)
        VALUES ($1, $2, $3, $4, $5::jsonb)
        """,
        job_id,
        user_id,
        format,
        len(rows),
        json.dumps(filters),
    )

               if rows:
        await conn.executemany(
            """
            INSERT INTO user_exported_businesses (
                user_id,
                business_id
            )
            VALUES ($1, $2)
            ON CONFLICT (user_id, business_id) DO NOTHING
            """,
            [
                (user_id, row["business_id"])
                for row in rows
            ],
        )

    filename = f"leads-{job_id}.{format}"

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


@router.get(
    "/v1/search-jobs/{job_id}/leads",
    response_model=LeadListResponse,
)
async def get_job_leads(
    job_id: UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    hot: bool | None = None,
    chatbot: Literal["YES", "NO", "UNKNOWN"] | None = None,
    wa_type: Literal["MANUAL", "AUTOMATED", "UNKNOWN"] | None = None,
    sort: Literal[
        "created_at", "confidence", "name", "hot_lead"
    ] = "created_at",
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    try:
        return await service.list_leads(
            conn=conn,
            job_id=job_id,
            user_id=UUID(str(current_user["id"])),
            limit=limit,
            offset=offset,
            hot=hot,
            chatbot=chatbot,
            wa_type=wa_type,
            sort=sort,
        )
    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Search job not found",
        )


@router.post(
    "/v1/leads/{lead_id}/feedback",
    response_model=LeadFeedbackResponse,
)
async def submit_lead_feedback(
    lead_id: UUID,
    request: LeadFeedbackRequest,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    try:
        return await service.submit_feedback(
            conn=conn,
            lead_id=lead_id,
            user_id=UUID(str(current_user["id"])),
            request=request,
        )
    except LookupError:
        raise HTTPException(
            status_code=404,
            detail="Lead not found",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        )
