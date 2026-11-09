"""Pure inspection-handoff schema and builder.

The caller must supply both identifiers:
- ``job_id`` comes from search/orchestration.
- ``business_id`` must already exist in ``businesses.id``.

This module validates and serializes the confirmed inspection payload only. It
does not generate IDs, write the database, publish events, or invoke inspection.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .normalization import (
    clean_http_url,
    normalize_country_code,
    normalize_e164,
    normalize_whitespace,
)
from .schemas import Candidate


def _optional_http_url(value: str | None) -> str | None:
    if value is None:
        return None
    if not str(value).strip():
        return None
    normalized = clean_http_url(value)
    if normalized is None:
        raise ValueError("must be a valid http(s) URL")
    return normalized


def _optional_e164(value: str | None) -> str | None:
    if value is None:
        return None
    if not str(value).strip():
        return None
    normalized = normalize_e164(value)
    if normalized is None:
        raise ValueError("must satisfy the database E.164 constraint")
    return normalized


class InspectionHandoff(BaseModel):
    """Confirmed request payload sent from discovery to inspection."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    business_id: UUID
    name: str = Field(min_length=1)
    website_url: str | None = None
    phone_e164: str | None = None
    country: str
    city: str = Field(min_length=1)
    niche: str = Field(min_length=1)
    source: str = Field(min_length=1)
    discovered_links: list[str] = Field(default_factory=list)

    @field_validator("name", "city", "niche", "source")
    @classmethod
    def _normalize_text(cls, value: str) -> str:
        normalized = normalize_whitespace(value)
        if not normalized:
            raise ValueError("must not be empty")
        return normalized

    @field_validator("country")
    @classmethod
    def _normalize_country(cls, value: str) -> str:
        normalized = normalize_country_code(value)
        if normalized is None:
            raise ValueError("must be a two-letter ISO code")
        return normalized

    @field_validator("website_url")
    @classmethod
    def _normalize_website_url(cls, value: str | None) -> str | None:
        return _optional_http_url(value)

    @field_validator("phone_e164")
    @classmethod
    def _normalize_phone_e164(cls, value: str | None) -> str | None:
        return _optional_e164(value)

    @field_validator("discovered_links")
    @classmethod
    def _normalize_discovered_links(cls, value: list[str]) -> list[str]:
        normalized_links: list[str] = []
        for link in value:
            normalized = clean_http_url(link)
            if normalized is None:
                raise ValueError("discovered_links must contain valid http(s) URLs")
            normalized_links.append(normalized)
        return normalized_links

    def to_payload(self) -> dict[str, Any]:
        """Return the JSON-safe request payload with UUIDs as strings."""

        return self.model_dump(mode="json")


def build_inspection_handoff(
    candidate: Candidate,
    *,
    job_id: str | UUID,
    business_id: str | UUID,
    discovered_links: list[str] | tuple[str, ...] = (),
) -> InspectionHandoff:
    """Build the confirmed inspection payload from a persisted candidate.

    ``business_id`` is not validated against the database here by design: this
    helper is pure. The persistence layer must return a real ``businesses.id``
    before the caller invokes this function.
    """

    return InspectionHandoff(
        job_id=job_id,
        business_id=business_id,
        name=candidate.name,
        website_url=candidate.website_url,
        phone_e164=candidate.phone_e164,
        country=candidate.country,
        city=candidate.city,
        niche=candidate.niche,
        source=candidate.source,
        discovered_links=list(discovered_links),
    )


build_handoff = build_inspection_handoff
