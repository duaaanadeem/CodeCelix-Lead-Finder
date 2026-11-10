"""Arq entrypoint for queued inspection requests."""

import asyncio

import httpx

from .schemas import InspectionRequest
from .service import inspect_business, persist_failed_inspection


async def on_inspection_requested(ctx: dict, payload: dict) -> dict:
    request = InspectionRequest.model_validate(payload)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            result, inspection_id = await inspect_business(request)
            return {"inspection_id": inspection_id, "result": result.model_dump(mode="json")}
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(2**attempt)
    status = "TIMEOUT" if isinstance(last_error, httpx.TimeoutException) else "ERROR"
    result, inspection_id = await persist_failed_inspection(
        request,
        f"inspection failed after three attempts: {last_error}",
        status,
    )
    return {"inspection_id": inspection_id, "result": result.model_dump(mode="json")}
