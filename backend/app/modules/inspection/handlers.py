"""Arq entrypoint for queued inspection requests."""

import asyncio

import httpx

from .schemas import InspectionRequest
from .service import inspect_business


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
    fallback = {
        "business_id": request.business_id,
        "inspector_version": "1.0",
        "status": "ERROR",
        "status_detail": "inspection failed after three attempts",
        "has_website": request.website_url is not None,
        "chatbot_value": "UNKNOWN",
        "wa_type": "UNKNOWN",
    }
    return {"inspection_id": None, "result": fallback}
