"""OpenStreetMap Overpass discovery provider.

Queries the Overpass API for businesses matching a niche around a city or tile
centroid and normalizes elements into shared :class:`Candidate` objects.
Requires no API key or billing account and pairs with ``GooglePlacesProvider``
via ``ProviderRegistry``.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..normalization import (
    clean_http_url,
    normalize_e164,
    normalize_niche_code,
    normalize_whitespace,
)
from ..resilience import CircuitBreaker, RetryPolicy, retry_async
from ..schemas import Candidate, DiscoveryQuery, ProviderPage
from .base import (
    DiscoveryProvider,
    ProviderInvalidRequestError,
    ProviderMetadata,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderTransientError,
)

_PROVIDER_NAME = "osm"
_MAX_TOTAL_RESULTS = 200

_NICHE_SELECTORS: dict[str, tuple[str, ...]] = {
    "CLINICS": (
        'nwr["amenity"~"^(clinic|doctors|dentist|hospital)$"]',
        'nwr["healthcare"~"^(clinic|doctor|dentist|centre|center|hospital|dermatology|optometrist|physiotherapist|psychotherapist)$"]',
    ),
    "REAL_ESTATE": (
        'nwr["office"~"^(estate_agent|property_management|real_estate|real_estate_agent)$"]',
        'nwr["shop"="estate_agent"]',
    ),
    "B2B_AGENCIES": (
        'nwr["office"~"^(advertising_agency|consulting|it|company|marketing|graphic_design|web_design|financial|accountant|lawyer|architect|recruitment)$"]',
    ),
    "SAAS": (
        'nwr["office"~"^(it|software|tech|telecommunication|company)$"]',
    ),
}

_FALLBACK_SELECTORS: tuple[str, ...] = (
    'nwr["office"]',
    'nwr["amenity"~"^(clinic|doctors|dentist)$"]',
)

_METADATA_TAG_KEYS = (
    "amenity",
    "healthcare",
    "office",
    "shop",
    "email",
    "contact:email",
    "contact:whatsapp",
)


@dataclass(frozen=True)
class OverpassConfig:
    """Injected configuration for :class:`OverpassProvider`."""

    base_url: str = "https://overpass-api.de/api/interpreter"
    fallback_urls: tuple[str, ...] = (
        "https://lz4.overpass-api.de/api/interpreter",
        "https://z.overpass-api.de/api/interpreter",
        "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    )
    timeout_seconds: float = 25.0
    query_timeout_seconds: int = 20
    default_radius_m: int = 15_000
    max_radius_m: int = 25_000
    max_results_per_query: int = 100
    min_request_interval_seconds: float = 1.0
    user_agent: str = "CodeCelixLeadFinderDiscovery/1.0 (+https://codecelix.com)"
    max_attempts: int = 4
    retry_base_delay: float = 0.5
    retry_max_delay: float = 4.0
    retry_jitter: float = 0.1
    circuit_failure_threshold: int = 5
    circuit_reset_timeout: float = 30.0

    def __post_init__(self) -> None:
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("Overpass base_url must be an http(s) URL")
        for url in self.fallback_urls:
            if not url.startswith(("http://", "https://")):
                raise ValueError("Overpass fallback_urls must contain http(s) URLs")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        if self.query_timeout_seconds < 1:
            raise ValueError("query_timeout_seconds must be at least 1")
        if self.default_radius_m < 1 or self.max_radius_m < 1:
            raise ValueError("radius bounds must be positive")
        if not 1 <= self.max_results_per_query <= _MAX_TOTAL_RESULTS:
            raise ValueError(
                f"max_results_per_query must be between 1 and {_MAX_TOTAL_RESULTS}"
            )
        if self.min_request_interval_seconds < 0:
            raise ValueError("min_request_interval_seconds must not be negative")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.retry_base_delay < 0 or self.retry_max_delay < 0:
            raise ValueError("retry delays must not be negative")
        if self.circuit_failure_threshold < 1:
            raise ValueError("circuit_failure_threshold must be at least 1")
        if self.circuit_reset_timeout < 0:
            raise ValueError("circuit_reset_timeout must not be negative")


class OverpassCenterRaw(BaseModel):
    """Raw Overpass way/relation centroid payload."""

    model_config = ConfigDict(extra="ignore")

    lat: float | None = None
    lon: float | None = None


class OverpassElementRaw(BaseModel):
    """Raw Overpass element returned inside ``elements``."""

    model_config = ConfigDict(extra="ignore")

    type: str
    id: int
    lat: float | None = None
    lon: float | None = None
    center: OverpassCenterRaw | None = None
    tags: dict[str, Any] = Field(default_factory=dict)


class OverpassResponseRaw(BaseModel):
    """Raw top-level Overpass JSON response."""

    model_config = ConfigDict(extra="ignore")

    elements: list[OverpassElementRaw] = Field(default_factory=list)


def _selectors_for_niche(niche: str | None) -> tuple[str, ...]:
    niche_code = normalize_niche_code(niche)
    if niche_code and niche_code in _NICHE_SELECTORS:
        return _NICHE_SELECTORS[niche_code]
    return _FALLBACK_SELECTORS


def build_overpass_ql(
    niche: str | None,
    latitude: float,
    longitude: float,
    radius_m: int,
    limit: int,
    timeout_seconds: int = 20,
) -> str:
    """Build a bounded Overpass QL spatial query for a niche and coordinate."""

    selectors = _selectors_for_niche(niche)
    clauses = "\n".join(
        f"  {selector}(around:{radius_m},{latitude:.5f},{longitude:.5f});"
        for selector in selectors
    )
    return (
        f"[out:json][timeout:{timeout_seconds}];\n"
        "(\n"
        f"{clauses}\n"
        ");\n"
        f"out center tags {limit};"
    )


class OverpassProvider(DiscoveryProvider):
    """OpenStreetMap Overpass API discovery adapter."""

    metadata = ProviderMetadata(
        name=_PROVIDER_NAME,
        display_name="OpenStreetMap Overpass",
        requires_api_key=False,
    )

    def __init__(
        self,
        config: OverpassConfig | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config or OverpassConfig()
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(self._config.timeout_seconds)
        )
        self._sleep = sleep
        self._clock = clock
        self._endpoints: tuple[str, ...] = tuple(
            dict.fromkeys((self._config.base_url, *self._config.fallback_urls))
        )
        self._endpoint_index = 0
        self._last_request_at: float | None = None
        # Fan-out emits one PlannedQuery per synonym keyword for the same tile;
        # deduplicate spatial Overpass calls so public servers aren't hammered.
        self._seen_spatial_keys: set[tuple[str, float, float, int]] = set()
        self._breaker = CircuitBreaker(
            failure_threshold=self._config.circuit_failure_threshold,
            reset_timeout=self._config.circuit_reset_timeout,
            clock=clock,
        )
        self._retry_policy = RetryPolicy(
            max_attempts=self._config.max_attempts,
            base_delay=self._config.retry_base_delay,
            max_delay=self._config.retry_max_delay,
            jitter=self._config.retry_jitter,
        )

    @property
    def config(self) -> OverpassConfig:
        return self._config

    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        """Execute a single spatial Overpass lookup for the query's coordinates."""

        if query.latitude is None or query.longitude is None:
            raise ProviderInvalidRequestError(
                "Overpass requires latitude and longitude",
                provider=_PROVIDER_NAME,
            )

        radius_m = min(
            query.radius_m or self._config.default_radius_m,
            self._config.max_radius_m,
        )
        niche_key = normalize_niche_code(query.niche) or "DEFAULT"
        spatial_key = (
            niche_key,
            round(query.latitude, 3),
            round(query.longitude, 3),
            radius_m,
        )
        if spatial_key in self._seen_spatial_keys:
            return ProviderPage(
                provider=_PROVIDER_NAME,
                candidates=[],
                next_page_token=None,
                raw_result_count=0,
            )

        limit = min(query.max_results, self._config.max_results_per_query)
        ql = build_overpass_ql(
            niche=query.niche,
            latitude=query.latitude,
            longitude=query.longitude,
            radius_m=radius_m,
            limit=limit,
            timeout_seconds=self._config.query_timeout_seconds,
        )

        page = await self._request_with_resilience(ql, query)
        self._seen_spatial_keys.add(spatial_key)
        return page

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _pace_requests(self) -> None:
        interval = self._config.min_request_interval_seconds
        if interval <= 0:
            return
        if self._last_request_at is not None:
            elapsed = self._clock() - self._last_request_at
            if elapsed < interval:
                await self._sleep(interval - elapsed)
        self._last_request_at = self._clock()

    async def _request_with_resilience(
        self, ql: str, query: DiscoveryQuery
    ) -> ProviderPage:
        self._breaker.before_call()

        try:
            page = await retry_async(
                lambda: self._send_request(ql, query),
                policy=self._retry_policy,
                sleep=self._sleep,
            )
        except Exception:
            self._breaker.record_failure()
            raise

        self._breaker.record_success()
        return page

    async def _send_request(self, ql: str, query: DiscoveryQuery) -> ProviderPage:
        await self._pace_requests()
        headers = {
            "User-Agent": self._config.user_agent,
            "Accept": "application/json",
        }
        url = self._endpoints[self._endpoint_index]

        try:
            response = await self._client.post(
                url,
                headers=headers,
                data={"data": ql},
                timeout=self._config.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            self._advance_endpoint()
            raise ProviderTimeoutError(
                "Overpass request timed out",
                provider=_PROVIDER_NAME,
            ) from exc
        except httpx.TransportError as exc:
            self._advance_endpoint()
            raise ProviderTransientError(
                "Overpass transport error",
                provider=_PROVIDER_NAME,
            ) from exc

        if response.status_code >= 400:
            err = self._map_http_error(response)
            if err.retryable:
                self._advance_endpoint()
            raise err

        content_type = (response.headers.get("content-type") or "").lower()
        if "text/html" in content_type or "xml" in content_type:
            self._advance_endpoint()
            raise ProviderTransientError(
                "Overpass mirror returned an HTML/XML error page instead of JSON",
                provider=_PROVIDER_NAME,
                status_code=response.status_code,
            )

        try:
            payload = response.json()
            parsed = OverpassResponseRaw.model_validate(payload)
        except (ValueError, ValidationError) as exc:
            raise ProviderResponseError(
                "Overpass returned an invalid response payload",
                provider=_PROVIDER_NAME,
                status_code=response.status_code,
            ) from exc

        candidates: list[Candidate] = []
        for element in parsed.elements:
            candidate = self._normalize_element(element, query)
            if candidate is not None:
                candidates.append(candidate)

        return ProviderPage(
            provider=_PROVIDER_NAME,
            candidates=candidates,
            next_page_token=None,
            raw_result_count=len(parsed.elements),
            request_id=response.headers.get("x-request-id"),
        )

    def _normalize_element(
        self, element: OverpassElementRaw, query: DiscoveryQuery
    ) -> Candidate | None:
        tags = {
            str(key): str(val)
            for key, val in element.tags.items()
            if val is not None
        }
        name = _first_non_empty(
            tags.get("name"),
            tags.get("name:en"),
            tags.get("official_name"),
            tags.get("brand"),
        )
        if not name:
            return None

        latitude, longitude = _extract_coordinates(element)
        website_url = _normalize_osm_url(
            _first_non_empty(
                tags.get("website"),
                tags.get("contact:website"),
                tags.get("url"),
            )
        )
        phone = _extract_phone(tags)
        address = _extract_address(tags)

        provider_metadata: dict[str, Any] = {
            "osm_type": element.type,
            "osm_id": element.id,
        }
        for key in _METADATA_TAG_KEYS:
            value = normalize_whitespace(tags.get(key))
            if value:
                provider_metadata[key] = value

        return Candidate(
            name=name,
            source=_PROVIDER_NAME,
            place_id=None,
            external_ref=f"{element.type}/{element.id}",
            website_url=website_url,
            phone=phone,
            address=address,
            country=query.country,
            city=query.city,
            city_geoname_id=query.city_geoname_id,
            niche=query.niche,
            lat=latitude,
            lng=longitude,
            maps_url=f"https://www.openstreetmap.org/{element.type}/{element.id}",
            provider_metadata=provider_metadata,
        )

    def _advance_endpoint(self) -> None:
        if len(self._endpoints) > 1:
            self._endpoint_index = (self._endpoint_index + 1) % len(self._endpoints)

    def _map_http_error(self, response: httpx.Response) -> Exception:
        status = response.status_code
        message = f"Overpass request failed with status {status}"

        if status == 429:
            return ProviderRateLimitError(
                message,
                provider=_PROVIDER_NAME,
                status_code=status,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )

        if status in (408, 504):
            return ProviderTimeoutError(
                message,
                provider=_PROVIDER_NAME,
                status_code=status,
            )

        if status == 425 or 500 <= status < 600:
            return ProviderTransientError(
                message,
                provider=_PROVIDER_NAME,
                status_code=status,
            )

        return ProviderInvalidRequestError(
            message,
            provider=_PROVIDER_NAME,
            status_code=status,
        )


def _first_non_empty(*values: str | None) -> str | None:
    for value in values:
        cleaned = normalize_whitespace(value)
        if cleaned:
            return cleaned
    return None


def _normalize_osm_url(raw_url: str | None) -> str | None:
    cleaned = clean_http_url(raw_url)
    if cleaned:
        return cleaned
    text = normalize_whitespace(raw_url)
    if not text or "://" in text or "." not in text or any(ch.isspace() for ch in text):
        return None
    return clean_http_url(f"https://{text}")


def _extract_phone(tags: dict[str, str]) -> str | None:
    candidates: list[str] = []
    for key in (
        "contact:whatsapp",
        "phone",
        "contact:phone",
        "mobile",
        "contact:mobile",
    ):
        raw = tags.get(key)
        if not raw:
            continue
        for part in str(raw).split(";"):
            cleaned = normalize_whitespace(part)
            if cleaned:
                candidates.append(cleaned)

    for candidate in candidates:
        if normalize_e164(candidate) is not None:
            return candidate
    return candidates[0] if candidates else None


def _extract_address(tags: dict[str, str]) -> str | None:
    full = normalize_whitespace(tags.get("addr:full"))
    if full:
        return full
    parts = [
        normalize_whitespace(tags.get(key))
        for key in (
            "addr:housenumber",
            "addr:street",
            "addr:suburb",
            "addr:city",
            "addr:postcode",
        )
    ]
    joined = ", ".join(part for part in parts if part)
    return joined or None


def _extract_coordinates(
    element: OverpassElementRaw,
) -> tuple[float | None, float | None]:
    raw_lat = element.lat
    raw_lon = element.lon
    if (raw_lat is None or raw_lon is None) and element.center is not None:
        raw_lat = element.center.lat
        raw_lon = element.center.lon
    if raw_lat is None or raw_lon is None:
        return None, None
    if -90 <= raw_lat <= 90 and -180 <= raw_lon <= 180:
        return raw_lat, raw_lon
    return None, None


def _parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(value.strip())
    except (TypeError, ValueError):
        return None
    if seconds < 0:
        return None
    return seconds
