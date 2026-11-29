from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict


class SearchFilters(BaseModel):
    whatsapp_confirmed_only: bool = True
    no_chatbot_only: bool = False
    manual_whatsapp_only: bool = False
    website_required: bool = False
    exclude_previously_exported: bool = True


class CreateSearchJobRequest(BaseModel):
    country: str = Field(min_length=2, max_length=2)
    niche: str = Field(min_length=1)
    city_ids: list[int] = Field(default_factory=list)
    all_cities: bool = False
    lead_count: int = Field(ge=1, le=200)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    idempotency_key: str | None = None


class SearchJobResponse(BaseModel):
    id: UUID
    country: str | None = None
    niche: str | None = None
    status: Literal[
        "QUEUED",
        "RUNNING",
        "COMPLETED",
        "PARTIAL",
        "FAILED",
        "CANCELLED",
    ]
    stop_reason: str | None = None
    lead_count: int
    accepted_count: int
    candidates_seen: int = 0
    queued_count: int = 0
    inspecting_count: int = 0
    inspected_count: int = 0
    rejected_count: int = 0
    failed_count: int = 0
    discovery_status: str | None = None
    discovery_queries_done: int = 0
    discovery_queries_total: int = 0
    current_city: str | None = None
    shortfall: dict | None = None
    shortfall_message: str | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class SearchJobCreatedResponse(BaseModel):
    job: SearchJobResponse
    message: str = "Search job created successfully"


class ActivityCandidateResponse(BaseModel):
    business_id: UUID
    name: str
    website_url: str | None = None
    status: str
    attempts: int = 0
    reject_reason: str | None = None
    last_error: str | None = None
    wa_status: str | None = None
    wa_type: str | None = None
    chatbot_value: str | None = None
    updated_at: datetime | None = None


class ActivityEventResponse(BaseModel):
    id: int
    type: str
    payload: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class JobActivityResponse(BaseModel):
    job_id: UUID
    status: str
    inspector_online: bool = False
    inspection_queue_depth: int = 0
    recent_events: list[ActivityEventResponse] = Field(default_factory=list)
    candidates: list[ActivityCandidateResponse] = Field(default_factory=list)
