"""Arq entrypoint for queued inspection requests."""

import asyncio

import httpx

from app.core.logging import logger

from .repository import is_job_running, mark_candidate_inspecting
from .schemas import InspectionRequest
from .service import inspect_business, persist_failed_inspection


async def on_inspection_requested(ctx: dict, payload: dict) -> dict:
    request = InspectionRequest.model_validate(payload)
    if not await is_job_running(request.job_id):
        return {"skipped": True, "reason": "job_not_running"}
    await mark_candidate_inspecting(request.job_id, request.business_id)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            result, inspection_id = await inspect_business(request)
            return {"inspection_id": inspection_id, "result": result.model_dump(mode="json")}
        except (
            httpx.TimeoutException,
            httpx.NetworkError,
            httpx.RemoteProtocolError,
            OSError,
        ) as exc:
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(2**attempt)
        except Exception as exc:
            logger.warning(
                "Inspection failed with non-retryable error",
                job_id=request.job_id,
                business_id=request.business_id,
                error=str(exc),
            )
            result, inspection_id = await persist_failed_inspection(
                request,
                f"inspection error: {exc}",
                "ERROR",
            )
            return {"inspection_id": inspection_id, "result": result.model_dump(mode="json")}
    status = "TIMEOUT" if isinstance(last_error, httpx.TimeoutException) else "ERROR"
    result, inspection_id = await persist_failed_inspection(
        request,
        f"inspection failed after three attempts: {last_error}",
        status,
    )
    return {"inspection_id": inspection_id, "result": result.model_dump(mode="json")}
