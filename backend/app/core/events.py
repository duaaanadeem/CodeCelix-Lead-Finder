"""Domain event schemas and publishing contract.

THE shared contract across all modules and async worker queues.
OWNER: Muhammad Ali (Database & Auth)
"""

from datetime import datetime, timezone
from typing import Any
import uuid
from pydantic import BaseModel, Field


class BaseEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SearchJobCreatedEvent(BaseEvent):
    job_id: str
    user_id: str
    country: str
    niche: str
    city_ids: list[int]
    lead_count: int
    filters: dict[str, Any]


class CandidatesDiscoveredEvent(BaseEvent):
    job_id: str
    business_ids: list[str]
    count: int
    source_query: str


class BusinessInspectedEvent(BaseEvent):
    job_id: str
    business_id: str
    inspection_id: str
    has_website: bool
    wa_number_e164: str | None
    wa_status: str | None
    wa_type: str | None
    chatbot_value: str
    confidence: float | None


class LeadAcceptedEvent(BaseEvent):
    job_id: str
    lead_id: str
    business_id: str
    accepted_count: int
    target_count: int


class SearchJobFinishedEvent(BaseEvent):
    job_id: str
    status: str  # COMPLETED | PARTIAL | FAILED | CANCELLED
    accepted_count: int
    target_count: int
    shortfall: dict[str, Any] | None = None


async def publish_event(event_name: str, payload: dict[str, Any], redis_client=None) -> None:
    """Publish a domain event to Redis or log in dev mode."""
    # In full async pipeline, this dispatches to Redis pub/sub or stream
    pass
