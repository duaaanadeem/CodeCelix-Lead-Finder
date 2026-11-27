"""Pydantic Lead response objects. OWNER: Mervat."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


FeedbackType = Literal[
    "CORRECT",
    "WRONG_WHATSAPP",
    "WRONG_CHATBOT",
    "NOT_RELEVANT",
]


class WebsiteResponse(BaseModel):
    url: str | None = None
    has_website: bool


class WhatsAppResponse(BaseModel):
    number: str
    status: Literal["CONFIRMED", "PROBABLE"]
    type: Literal["MANUAL", "AUTOMATED", "UNKNOWN"]
    type_confidence: Decimal | None = None
    source_url: str | None = None


class ChatbotResponse(BaseModel):
    value: Literal["YES", "NO", "UNKNOWN"]
    vendor: str | None = None
    kind: Literal["AI_BOT", "LIVE_CHAT", "UNKNOWN_WIDGET"] | None = None


class LeadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    business_name: str
    niche: str
    country: str
    city: str | None = None
    website: WebsiteResponse
    whatsapp: WhatsAppResponse
    chatbot: ChatbotResponse
    hot_lead: bool
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    confidence: Decimal | None = None
    evidence_url: str | None = None
    checked_at: datetime
    exported_at: datetime | None = None


class LeadListResponse(BaseModel):
    items: list[LeadResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0)


class LeadFeedbackRequest(BaseModel):
    type: FeedbackType
    note: str | None = Field(default=None, max_length=2000)


class LeadFeedbackResponse(BaseModel):
    id: UUID
    lead_id: UUID
    user_id: UUID
    type: FeedbackType
    note: str | None = None
    created_at: datetime