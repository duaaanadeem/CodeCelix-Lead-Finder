"""Pydantic schemas for the discovery module. OWNER: Huzaifa.

Provider-specific raw payloads stay in the provider implementation (for Google
Places see ``providers/google_places.py``). Everything that leaves a provider has
already been normalized into :class:`Candidate`.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .normalization import (
    clean_http_url,
    normalize_country_code,
    normalize_domain,
    normalize_e164,
    normalize_niche_code,
    normalize_whitespace,
)


class DiscoveryQuery(BaseModel):
    """One provider-agnostic search query produced by the fan-out layer."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text_query: str = Field(min_length=1)
    country: str | None = None
    niche: str | None = None
    city: str | None = None
    city_geoname_id: int | None = Field(default=None, ge=1)
    district: str | None = None
    language: str = "en"
    region_code: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_m: int | None = Field(default=None, ge=1, le=50_000)
    page_size: int = Field(default=20, ge=1, le=20)
    max_results: int = Field(default=60, ge=1, le=60)
    page_token: str | None = None

    @field_validator("text_query")
    @classmethod
    def _normalize_text_query(cls, value: str) -> str:
        normalized = normalize_whitespace(value)
        if not normalized:
            raise ValueError("text_query must not be empty")
        return normalized

    @field_validator("country")
    @classmethod
    def _normalize_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_country_code(value)
        if normalized is None:
            raise ValueError("country must be a two-letter ISO code")
        return normalized

    @field_validator("niche")
    @classmethod
    def _normalize_niche(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_niche_code(value)
        if normalized is None:
            raise ValueError("niche must be an upper-case database code")
        return normalized

    @model_validator(mode="after")
    def _validate_scope_and_location(self) -> "DiscoveryQuery":
        if (self.country is None) != (self.niche is None):
            raise ValueError("country and niche must be provided together")
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class Candidate(BaseModel):
    """Normalized business candidate, independent of any provider's raw format."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str
    source: str = Field(min_length=1)
    place_id: str | None = None
    external_ref: str | None = None
    website_url: str | None = None
    canonical_domain: str | None = None
    phone: str | None = None
    phone_e164: str | None = None
    address: str | None = None
    country: str | None = None
    city: str | None = None
    city_geoname_id: int | None = Field(default=None, ge=1)
    niche: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    maps_url: str | None = None
    provider_metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str) -> str:
        normalized = normalize_whitespace(value)
        if not normalized:
            raise ValueError("candidate name must not be empty")
        return normalized

    @field_validator("country")
    @classmethod
    def _normalize_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_country_code(value)
        if normalized is None:
            raise ValueError("country must be a two-letter ISO code")
        return normalized

    @field_validator("niche")
    @classmethod
    def _normalize_niche(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_niche_code(value)
        if normalized is None:
            raise ValueError("niche must be an upper-case database code")
        return normalized

    @field_validator("phone_e164")
    @classmethod
    def _normalize_phone_e164(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_e164(value)
        if normalized is None:
            raise ValueError("phone_e164 must satisfy the database E.164 constraint")
        return normalized

    @model_validator(mode="after")
    def _derive_normalized_fields(self) -> "Candidate":
        if (self.country is None) != (self.niche is None):
            raise ValueError("country and niche must be provided together")

        if self.website_url is not None:
            self.website_url = clean_http_url(self.website_url)

        if self.canonical_domain is not None:
            self.canonical_domain = normalize_domain(self.canonical_domain)
        elif self.website_url is not None:
            self.canonical_domain = normalize_domain(self.website_url)

        if self.phone is not None:
            self.phone = normalize_whitespace(self.phone)

        if self.phone_e164 is None and self.phone is not None:
            self.phone_e164 = normalize_e164(self.phone)

        if self.maps_url is not None:
            self.maps_url = clean_http_url(self.maps_url)

        return self

    @property
    def has_dedup_key(self) -> bool:
        """Whether the candidate carries a usable database deduplication key."""

        return bool(self.dedup_keys())

    def dedup_keys(self) -> tuple[str, ...]:
        """Return namespaced matching keys, in priority order.

        The caller (Stage B/C) decides which keys are authoritative. This method
        deliberately does not collapse businesses on its own.
        """

        keys: list[str] = []
        if self.place_id:
            keys.append(f"place:{self.place_id}")
        if self.canonical_domain:
            keys.append(f"domain:{self.canonical_domain}")
        if self.phone_e164:
            keys.append(f"phone:{self.phone_e164}")
        if self.external_ref:
            keys.append(f"ref:{self.source}:{self.external_ref}")
        return tuple(keys)


class ProviderPage(BaseModel):
    """A single normalized page returned by a provider."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    provider: str = Field(min_length=1)
    candidates: list[Candidate] = Field(default_factory=list)
    next_page_token: str | None = None
    raw_result_count: int = Field(default=0, ge=0)
    request_id: str | None = None


# Backwards-friendly alias matching the module's documented schema name.
ProviderResult = ProviderPage


class DiscoveryStats(BaseModel):
    """Counters returned by the discovery service (populated in a later stage)."""

    model_config = ConfigDict(extra="forbid")

    queries_executed: int = Field(default=0, ge=0)
    provider_calls: int = Field(default=0, ge=0)
    raw_results: int = Field(default=0, ge=0)
    normalized: int = Field(default=0, ge=0)
    duplicates: int = Field(default=0, ge=0)
    suppressed: int = Field(default=0, ge=0)
    stored: int = Field(default=0, ge=0)
