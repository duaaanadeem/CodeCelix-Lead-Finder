
import asyncio
import json
from uuid import UUID

import asyncpg
from fastapi import (
    APIRouter,
    Depends,
    Header,
    Query,
    Request,
    status,
)
from fastapi.responses import Response, StreamingResponse

from app.core.db import get_db_pool
from app.core.deps import get_current_user, get_db
from app.modules.search import progress, service
from app.modules.search.schemas import (
    CreateSearchJobRequest,
    JobActivityResponse,
    SearchJobCreatedResponse,
    SearchJobResponse,
)


router = APIRouter(
    prefix="/v1/search-jobs",
    tags=["Search Jobs"],
)


def _serialize_job(job: asyncpg.Record | dict) -> dict:
    data = dict(job)
    if isinstance(data.get("country"), str):
        data["country"] = data["country"].strip()
    shortfall = data.get("shortfall")
    if isinstance(shortfall, str):
        data["shortfall"] = json.loads(shortfall)
    discovery_state = data.get("discovery_state")
    if isinstance(discovery_state, str):
        try:
            discovery_state = json.loads(discovery_state)
        except ValueError:
            discovery_state = None
    if isinstance(discovery_state, dict):
        if data.get("discovery_status") is None:
            data["discovery_status"] = discovery_state.get("status")
        data["discovery_queries_done"] = int(
            discovery_state.get("queries_executed") or 0
        )
        data["discovery_queries_total"] = int(
            discovery_state.get("total_queries") or 0
        )
        data["current_city"] = discovery_state.get("current_city")
        live_found = int(discovery_state.get("candidates_found") or 0)
        data["candidates_seen"] = max(
            int(data.get("candidates_seen") or 0),
            live_found,
        )
    return data


@router.post(
    "",
    response_model=SearchJobCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_search_job(
    request: CreateSearchJobRequest,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    job = await service.create_job(
        conn=conn,
        user_id=UUID(str(current_user["id"])),
        request=request,
    )

    return {
        "job": _serialize_job(job),
        "message": "Search job created successfully",
    }


@router.get("", response_model=list[SearchJobResponse])
async def get_search_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    jobs = await service.get_job_history(
        conn=conn,
        user_id=UUID(str(current_user["id"])),
        limit=limit,
        offset=offset,
    )
    return [_serialize_job(job) for job in jobs]


@router.get(
    "/{job_id}",
    response_model=SearchJobResponse,
)
async def get_search_job(
    job_id: UUID,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    job = await service.get_job(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
    )
    return _serialize_job(job)


@router.post(
    "/{job_id}/cancel",
    response_model=SearchJobResponse,
)
async def cancel_search_job(
    job_id: UUID,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    job = await service.cancel_job(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
    )
    return _serialize_job(job)


@router.post(
    "/{job_id}/resume",
    response_model=SearchJobResponse,
)
async def resume_search_job(
    job_id: UUID,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    job = await service.resume_job(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
    )
    return _serialize_job(job)


@router.delete(
    "/{job_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_search_job(
    job_id: UUID,
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    await service.delete_job(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{job_id}/activity",
    response_model=JobActivityResponse,
)
async def get_search_job_activity(
    job_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    return await service.get_job_activity(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
        limit=limit,
    )


@router.get("/{job_id}/events")
async def stream_job_events(
    job_id: UUID,
    request: Request,
    last_event_id: int = Header(
        default=0,
        alias="Last-Event-ID",
        ge=0,
    ),
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    # Verify ownership before opening the event stream.
    await service.get_job(
        conn=conn,
        job_id=job_id,
        user_id=UUID(str(current_user["id"])),
    )

    pool = get_db_pool()

    async def event_stream():
        cursor = last_event_id

        while not await request.is_disconnected():
            async with pool.acquire() as stream_conn:
                events = await progress.get_job_events(
                    conn=stream_conn,
                    job_id=job_id,
                    last_event_id=cursor,
                )

            for event in events:
                cursor = event["id"]

                raw_payload = event["payload"]
                payload = (
                    raw_payload
                    if isinstance(raw_payload, str)
                    else json.dumps(raw_payload, default=str)
                )

                yield (
                    f"id: {event['id']}\n"
                    f"event: {event['type']}\n"
                    f"data: {payload}\n\n"
                )

            if not events:
                yield ": keep-alive\n\n"

            await asyncio.sleep(2)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
