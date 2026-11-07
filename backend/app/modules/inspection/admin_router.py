"""Admin endpoints for chatbot signature management."""

import asyncpg
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.deps import get_db, require_role

from .signatures import invalidate_signature_cache


router = APIRouter(prefix="/v1/admin", tags=["Inspection Administration"])


class ChatbotSignatureRequest(BaseModel):
    vendor_id: int = Field(gt=0)
    match_type: str
    pattern: str = Field(min_length=1)


@router.put("/chatbot-signatures")
async def upsert_chatbot_signature(
    request: ChatbotSignatureRequest,
    _admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
) -> dict[str, object]:
    await conn.execute(
        """
        INSERT INTO chatbot_signatures (vendor_id, match_type, pattern)
        VALUES ($1, $2, $3)
        ON CONFLICT (vendor_id, match_type, pattern)
        DO UPDATE SET enabled = true
        """,
        request.vendor_id,
        request.match_type,
        request.pattern,
    )
    invalidate_signature_cache()
    return {"status": "ok"}
