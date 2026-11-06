"""Google Places API (New) discovery provider. OWNER: Huzaifa.

Implements Text Search (``places:searchText``) with:

- field masks so only required fields are requested,
- page tokens (max 20 results per page, max 60 results per query),
- safe error mapping (auth / invalid request / rate limit / transient),
- retry + circuit breaker through :mod:`app.modules.discovery.resilience`,
- normalization into the shared :class:`Candidate` schema.

Raw Google payloads are represented by the ``Google*Raw`` models below and never
leave this module. Persistence of Google content is intentionally not decided
here; the caller receives in-memory candidates only.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..normalization import clean_http_url, normalize_whitespace
from ..resilience import CircuitBreaker, RetryPolicy, retry_async
from ..schemas import Candidate, DiscoveryQuery, ProviderPage
from .base import (
    DiscoveryProvider,
    ProviderAuthError,
    ProviderInvalidRequestError,
    ProviderMetadata,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderTransientError,
)

_PROVIDER_NAME = "google_places"
_TEXT_SEARCH_PATH = "/places:searchText"
_MAX_PAGE_SIZE = 20
_MAX_TOTAL_RESULTS = 60
_MAX_PAGES = 3

_FIELD_MASK = ",".join(
    (
        "places.id",
        "places.displayName",
        "places.formattedAddress",
        "places.location",
        "places.googleMapsUri",
        "places.websiteUri",
        "places.nationalPhoneNumber",
        "places.internationalPhoneNumber",
        "places.businessStatus",
        "places.types",
        "places.primaryTypeDisplayName",
        "nextPageToken",
    )
)


@dataclass(frozen=True)
class GooglePlacesConfig:
    """Injected configuration for :class:`GooglePlacesProvider`.

    The caller supplies these values from the shared settings system; this module
    never reads environment variables directly.
    """

    api_key: str
    base_url: str = "https://places.googleapis.com/v1"
    timeout_seconds: float = 10.0
    max_results_per_query: int = _MAX_TOTAL_RESULTS
    language_code: str | None = None
    region_code: str | None = None
    max_attempts: int = 3
    retry_base_delay: float = 0.25
    retry_max_delay: float = 4.0
    retry_jitter: float = 0.1
    circuit_failure_threshold: int = 5
    circuit_reset_timeout: float = 30.0

    def __post_init__(self) -> None:
        if not self.api_key or not self.api_key.strip():
            raise ValueError("Google Places API key is required")
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("Google Places base_url must be an http(s) URL")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be greater than zero")
        if not 1 <= self.max_results_per_query <= _MAX_TOTAL_RESULTS:
            raise ValueError(
                f"max_results_per_query must be between 1 and {_MAX_TOTAL_RESULTS}"
            )
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.retry_base_delay < 0 or self.retry_max_delay < 0:
            raise ValueError("retry delays must not be negative")
        if self.circuit_failure_threshold < 1:
            raise ValueError("circuit_failure_threshold must be at least 1")
        if self.circuit_reset_timeout < 0:
            raise ValueError("circuit_reset_timeout must not be negative")


class GoogleLocalizedText(BaseModel):
    """Raw ``displayName`` / ``primaryTypeDisplayName`` payload."""

    model_config = ConfigDict(extra="ignore")

    text: str | None = None
    languageCode: str | None = None


class GoogleLatLng(BaseModel):
    """Raw ``location`` payload."""

    model_config = ConfigDict(extra="ignore")

    latitude: float | None = None
    longitude: float | None = None


class GooglePlaceRaw(BaseModel):
    """Raw place object returned by Google Text Search."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str | None = None
    display_name: GoogleLocalizedText | None = Field(default=None, alias="displayName")
    formatted_address: str | None = Field(default=None, alias="formattedAddress")
    location: GoogleLatLng | None = None
    google_maps_uri: str | None = Field(default=None, alias="googleMapsUri")
    website_uri: str | None = Field(default=None, alias="websiteUri")
    national_phone_number: str | None = Field(default=None, alias="nationalPhoneNumber")
    international_phone_number: str | None = Field(
        default=None, alias="internationalPhoneNumber"
    )
    business_status: str | None = Field(default=None, alias="businessStatus")
    types: list[str] = Field(default_factory=list)
    primary_type_display_name: GoogleLocalizedText | None = Field(
        default=None, alias="primaryTypeDisplayName"
    )


class GoogleTextSearchRaw(BaseModel):
    """Raw top-level Text Search response."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    places: list[GooglePlaceRaw] = Field(default_factory=list)
    next_page_token: str | None = Field(default=None, alias="nextPageToken")


class GooglePlacesProvider(DiscoveryProvider):
    """Google Places API (New) Text Search adapter."""

    metadata = ProviderMetadata(
        name=_PROVIDER_NAME,
        display_name="Google Places",
        requires_api_key=True,
    )

    def __init__(
        self,
        config: GooglePlacesConfig,
        *,
        client: httpx.AsyncClient | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(config.timeout_seconds)
        )
        self._sleep = sleep
        self._breaker = CircuitBreaker(
            failure_threshold=config.circuit_failure_threshold,
            reset_timeout=config.circuit_reset_timeout,
            clock=clock,
        )
        self._retry_policy = RetryPolicy(
            max_attempts=config.max_attempts,
            base_delay=config.retry_base_delay,
            max_delay=config.retry_max_delay,
            jitter=config.retry_jitter,
        )

    @property
    def config(self) -> GooglePlacesConfig:
        return self._config

    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        """Execute a single Text Search request."""

        if query.latitude is None and query.longitude is not None:
            raise ProviderInvalidRequestError(
                "latitude and longitude must be provided together",
                provider=_PROVIDER_NAME,
            )

        payload: dict[str, Any] = {
            "textQuery": query.text_query,
            "pageSize": max(1, min(query.page_size, _MAX_PAGE_SIZE)),
        }

        language_code = query.language or self._config.language_code
        if language_code:
            payload["languageCode"] = language_code

        region_code = query.region_code or self._config.region_code
        if region_code:
            payload["regionCode"] = region_code

        if query.page_token:
            payload["pageToken"] = query.page_token

        if query.latitude is not None and query.longitude is not None:
            radius = float(query.radius_m or 50_000)
            payload["locationBias"] = {
                "circle": {
                    "center": {
                        "latitude": query.latitude,
                        "longitude": query.longitude,
                    },
                    "radius": radius,
                }
            }

        return await self._request_with_resilience(payload, query)

    async def search_all(self, query: DiscoveryQuery) -> ProviderPage:
        """Follow page tokens until ``max_results`` or the provider ceiling."""

        max_results = min(
            query.max_results,
            self._config.max_results_per_query,
            _MAX_TOTAL_RESULTS,
        )

        collected: list[Candidate] = []
        raw_result_count = 0
        request_id: str | None = None
        token = query.page_token
        pages = 0

        while len(collected) < max_results and pages < _MAX_PAGES:
            page_query = query.model_copy(
                update={
                    "page_token": token,
                    "page_size": min(_MAX_PAGE_SIZE, max_results - len(collected)),
                }
            )
            page = await self.search(page_query)
            pages += 1
            raw_result_count += page.raw_result_count
            request_id = page.request_id or request_id
            collected.extend(page.candidates)
            token = page.next_page_token

            if not token:
                break

        return ProviderPage(
            provider=_PROVIDER_NAME,
            candidates=collected[:max_results],
            next_page_token=token,
            raw_result_count=raw_result_count,
            request_id=request_id,
        )

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _request_with_resilience(
        self, payload: dict[str, Any], query: DiscoveryQuery
    ) -> ProviderPage:
        self._breaker.before_call()

        try:
            page = await retry_async(
                lambda: self._send_request(payload, query),
                policy=self._retry_policy,
                sleep=self._sleep,
            )
        except Exception:
            self._breaker.record_failure()
            raise

        self._breaker.record_success()
        return page

    async def _send_request(
        self, payload: dict[str, Any], query: DiscoveryQuery
    ) -> ProviderPage:
        headers = {
            "X-Goog-Api-Key": self._config.api_key,
            "X-Goog-FieldMask": _FIELD_MASK,
            "Content-Type": "application/json",
        }
        url = f"{self._config.base_url.rstrip('/')}{_TEXT_SEARCH_PATH}"

        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload,
                timeout=self._config.timeout_seconds,
            )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError(
                "Google Places request timed out",
                provider=_PROVIDER_NAME,
            ) from exc
        except httpx.TransportError as exc:
            raise ProviderTransientError(
                "Google Places transport error",
                provider=_PROVIDER_NAME,
            ) from exc

        if response.status_code >= 400:
            raise self._map_http_error(response)

        try:
            raw_payload = response.json()
        except ValueError as exc:
            raise ProviderResponseError(
                "Google Places returned a non-JSON response",
                provider=_PROVIDER_NAME,
                status_code=response.status_code,
            ) from exc

        try:
            parsed = GoogleTextSearchRaw.model_validate(raw_payload)
        except ValidationError as exc:
            raise ProviderResponseError(
                "Google Places returned an unexpected response shape",
                provider=_PROVIDER_NAME,
                status_code=response.status_code,
            ) from exc

        candidates: list[Candidate] = []
        for place in parsed.places:
            candidate = self._normalize_place(place, query)
            if candidate is not None:
                candidates.append(candidate)

        return ProviderPage(
            provider=_PROVIDER_NAME,
            candidates=candidates,
            next_page_token=parsed.next_page_token,
            raw_result_count=len(parsed.places),
            request_id=response.headers.get("x-request-id"),
        )

    def _normalize_place(
        self, place: GooglePlaceRaw, query: DiscoveryQuery
    ) -> Candidate | None:
        name = normalize_whitespace(
            place.display_name.text if place.display_name is not None else None
        )
        if not name:
            return None

        phone = place.international_phone_number or place.national_phone_number
        phone = normalize_whitespace(phone)

        latitude: float | None = None
        longitude: float | None = None
        if place.location is not None:
            raw_lat = place.location.latitude
            raw_lng = place.location.longitude
            if raw_lat is not None and raw_lng is not None:
                if -90 <= raw_lat <= 90 and -180 <= raw_lng <= 180:
                    latitude = raw_lat
                    longitude = raw_lng

        provider_metadata: dict[str, Any] = {}
        if place.business_status:
            provider_metadata["business_status"] = place.business_status
        if place.types:
            provider_metadata["types"] = list(place.types)
        if place.primary_type_display_name is not None:
            primary_type = normalize_whitespace(place.primary_type_display_name.text)
            if primary_type:
                provider_metadata["primary_type"] = primary_type

        return Candidate(
            name=name,
            source=_PROVIDER_NAME,
            place_id=place.id,
            external_ref=place.id,
            website_url=clean_http_url(place.website_uri),
            phone=phone,
            address=normalize_whitespace(place.formatted_address),
            country=query.country,
            city=query.city,
            city_geoname_id=query.city_geoname_id,
            niche=query.niche,
            lat=latitude,
            lng=longitude,
            maps_url=clean_http_url(place.google_maps_uri),
            provider_metadata=provider_metadata,
        )

    def _map_http_error(self, response: httpx.Response) -> Exception:
        status = response.status_code
        message = self._extract_error_message(response)

        if status in (401, 403):
            return ProviderAuthError(
                message,
                provider=_PROVIDER_NAME,
                status_code=status,
            )

        if status == 429:
            return ProviderRateLimitError(
                message,
                provider=_PROVIDER_NAME,
                status_code=status,
                retry_after=_parse_retry_after(response.headers.get("Retry-After")),
            )

        if status in (408, 425) or 500 <= status < 600:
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

    @staticmethod
    def _extract_error_message(response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            payload = None

        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                detail = error.get("message")
                if isinstance(detail, str) and detail.strip():
                    return f"Google Places error ({response.status_code}): {detail.strip()}"

        return f"Google Places request failed with status {response.status_code}"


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
