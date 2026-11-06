"""Mocked Google Places provider tests. OWNER: Huzaifa.

All HTTP traffic goes through ``httpx.MockTransport``; no live API calls and no
real API keys are used.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.modules.discovery.providers.base import (
    DiscoveryProvider,
    ProviderAuthError,
    ProviderInvalidRequestError,
    ProviderMetadata,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderTransientError,
)
from app.modules.discovery.providers.google_places import (
    GooglePlacesConfig,
    GooglePlacesProvider,
)
from app.modules.discovery.providers.registry import (
    ProviderRegistry,
    ProviderRegistrationError,
    UnknownProviderError,
)
from app.modules.discovery.resilience import CircuitOpenError
from app.modules.discovery.schemas import DiscoveryQuery, ProviderPage

Handler = Callable[[httpx.Request], httpx.Response]


def make_config(**overrides: Any) -> GooglePlacesConfig:
    values: dict[str, Any] = {
        "api_key": "test-key",
        "base_url": "https://places.test/v1",
        "max_attempts": 2,
        "retry_base_delay": 0.0,
        "retry_max_delay": 0.0,
        "retry_jitter": 0.0,
        "circuit_failure_threshold": 5,
        "circuit_reset_timeout": 60.0,
    }
    values.update(overrides)
    return GooglePlacesConfig(**values)


def place(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "places/abc",
        "displayName": {"text": "Acme Clinic", "languageCode": "en"},
        "formattedAddress": "Dubai Marina, Dubai, UAE",
        "location": {"latitude": 25.0805, "longitude": 55.1403},
        "googleMapsUri": "https://maps.google.com/?cid=123",
        "websiteUri": "https://www.acme.ae/contact",
        "internationalPhoneNumber": "+971 50 123 4567",
        "nationalPhoneNumber": "050 123 4567",
        "businessStatus": "OPERATIONAL",
        "types": ["doctor", "health"],
        "primaryTypeDisplayName": {"text": "Medical clinic"},
    }
    payload.update(overrides)
    return payload


def make_sleep_sink() -> tuple[list[float], Callable[[float], Any]]:
    calls: list[float] = []

    async def sleep(delay: float) -> None:
        calls.append(delay)

    return calls, sleep


@pytest.mark.asyncio
async def test_parses_and_normalizes_successful_response() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"places": [place()], "nextPageToken": "next-token"},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)
        query = DiscoveryQuery(
            text_query="clinics in Dubai Marina",
            country="AE",
            niche="CLINICS",
            city="Dubai",
            city_geoname_id=292223,
            latitude=25.0805,
            longitude=55.1403,
            radius_m=5000,
        )

        page = await provider.search(query)

    assert page.provider == "google_places"
    assert page.next_page_token == "next-token"
    assert page.raw_result_count == 1
    assert len(page.candidates) == 1

    candidate = page.candidates[0]
    assert candidate.name == "Acme Clinic"
    assert candidate.source == "google_places"
    assert candidate.place_id == "places/abc"
    assert candidate.external_ref == "places/abc"
    assert candidate.website_url == "https://www.acme.ae/contact"
    assert candidate.canonical_domain == "acme.ae"
    assert candidate.phone == "+971 50 123 4567"
    assert candidate.phone_e164 == "+971501234567"
    assert candidate.address == "Dubai Marina, Dubai, UAE"
    assert candidate.country == "AE"
    assert candidate.city == "Dubai"
    assert candidate.city_geoname_id == 292223
    assert candidate.niche == "CLINICS"
    assert candidate.lat == pytest.approx(25.0805)
    assert candidate.lng == pytest.approx(55.1403)
    assert candidate.maps_url == "https://maps.google.com/?cid=123"
    assert candidate.provider_metadata["business_status"] == "OPERATIONAL"
    assert candidate.provider_metadata["types"] == ["doctor", "health"]
    assert candidate.provider_metadata["primary_type"] == "Medical clinic"

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == "https://places.test/v1/places:searchText"
    assert request.headers["X-Goog-Api-Key"] == "test-key"
    field_mask = request.headers["X-Goog-FieldMask"]
    assert "places.displayName" in field_mask
    assert "places.websiteUri" in field_mask
    assert "nextPageToken" in field_mask

    body = json.loads(request.content)
    assert body["textQuery"] == "clinics in Dubai Marina"
    assert body["pageSize"] == 20
    assert body["languageCode"] == "en"
    assert body["locationBias"]["circle"]["radius"] == 5000.0
    assert body["locationBias"]["circle"]["center"]["latitude"] == pytest.approx(25.0805)


@pytest.mark.asyncio
async def test_missing_optional_fields_are_handled_safely() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "places": [
                    {"id": "places/minimal", "displayName": {"text": "Minimal Clinic"}},
                    {"id": "places/no-name"},
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        page = await provider.search(DiscoveryQuery(text_query="clinics"))

    assert page.raw_result_count == 2
    assert len(page.candidates) == 1

    candidate = page.candidates[0]
    assert candidate.name == "Minimal Clinic"
    assert candidate.website_url is None
    assert candidate.canonical_domain is None
    assert candidate.phone is None
    assert candidate.address is None
    assert candidate.lat is None
    assert candidate.lng is None
    assert candidate.has_dedup_key is True


@pytest.mark.asyncio
async def test_empty_result_set_is_valid() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"places": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        page = await provider.search(DiscoveryQuery(text_query="nothing"))

    assert page.candidates == []
    assert page.raw_result_count == 0
    assert page.next_page_token is None


@pytest.mark.asyncio
async def test_search_forwards_page_token_and_page_size() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(200, json={"places": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        await provider.search(
            DiscoveryQuery(text_query="clinics", page_token="token-2", page_size=7)
        )

    assert captured[0]["pageToken"] == "token-2"
    assert captured[0]["pageSize"] == 7


@pytest.mark.asyncio
async def test_search_all_follows_pagination_until_exhausted() -> None:
    tokens: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        tokens.append(body.get("pageToken"))
        if body.get("pageToken") is None:
            return httpx.Response(
                200,
                json={
                    "places": [place(id="p1", displayName={"text": "One"})],
                    "nextPageToken": "t2",
                },
            )
        if body.get("pageToken") == "t2":
            return httpx.Response(
                200,
                json={
                    "places": [place(id="p2", displayName={"text": "Two"})],
                    "nextPageToken": "t3",
                },
            )
        return httpx.Response(
            200,
            json={"places": [place(id="p3", displayName={"text": "Three"})]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        page = await provider.search_all(DiscoveryQuery(text_query="clinics", max_results=60))

    assert tokens == [None, "t2", "t3"]
    assert [candidate.place_id for candidate in page.candidates] == ["p1", "p2", "p3"]
    assert page.next_page_token is None
    assert page.raw_result_count == 3


@pytest.mark.asyncio
async def test_search_all_respects_max_results() -> None:
    captured: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "places": [
                    place(id=f"p{index}", displayName={"text": f"Place {index}"})
                    for index in range(20)
                ],
                "nextPageToken": "more",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        page = await provider.search_all(DiscoveryQuery(text_query="clinics", max_results=5))

    assert len(captured) == 1
    assert captured[0]["pageSize"] == 5
    assert len(page.candidates) == 5
    assert page.next_page_token == "more"


@pytest.mark.asyncio
async def test_invalid_request_is_not_retried() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(400, json={"error": {"message": "Invalid field mask"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        with pytest.raises(ProviderInvalidRequestError) as exc_info:
            await provider.search(DiscoveryQuery(text_query="bad"))

    assert len(requests) == 1
    assert sleeps == []
    assert "Invalid field mask" in str(exc_info.value)
    assert "test-key" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_auth_error_is_not_retried() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(403, json={"error": {"message": "API key not authorized"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        with pytest.raises(ProviderAuthError):
            await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(requests) == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_rate_limit_retries_and_honours_retry_after() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) < 3:
            return httpx.Response(
                429,
                headers={"Retry-After": "2.5"},
                json={"error": {"message": "Rate limited"}},
            )
        return httpx.Response(200, json={"places": [place()]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(
            make_config(max_attempts=3), client=client, sleep=sleep
        )

        page = await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(requests) == 3
    assert sleeps == [2.5, 2.5]
    assert len(page.candidates) == 1


@pytest.mark.asyncio
async def test_transient_server_error_retries_then_succeeds() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(503, json={"error": {"message": "Unavailable"}})
        return httpx.Response(200, json={"places": [place()]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(
            make_config(max_attempts=2, retry_base_delay=0.5, retry_max_delay=0.5),
            client=client,
            sleep=sleep,
        )

        page = await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(requests) == 2
    assert sleeps == [0.5]
    assert len(page.candidates) == 1


@pytest.mark.asyncio
async def test_timeout_is_retried_then_raised() -> None:
    attempts: list[int] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        raise httpx.TimeoutException("timed out", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(
            make_config(max_attempts=2, retry_base_delay=0.25, retry_max_delay=0.25),
            client=client,
            sleep=sleep,
        )

        with pytest.raises(ProviderTimeoutError):
            await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(attempts) == 2
    assert sleeps == [0.25]


@pytest.mark.asyncio
async def test_non_json_response_raises_provider_response_error() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=b"not-json", headers={"Content-Type": "text/plain"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        with pytest.raises(ProviderResponseError):
            await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(requests) == 1
    assert sleeps == []


@pytest.mark.asyncio
async def test_unexpected_response_shape_raises_provider_response_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"places": "not-a-list"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        _, sleep = make_sleep_sink()
        provider = GooglePlacesProvider(make_config(), client=client, sleep=sleep)

        with pytest.raises(ProviderResponseError):
            await provider.search(DiscoveryQuery(text_query="clinics"))


@pytest.mark.asyncio
async def test_circuit_breaker_opens_after_repeated_failures() -> None:
    requests: list[httpx.Request] = []
    sleeps, sleep = make_sleep_sink()

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(500, json={"error": {"message": "Server error"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = GooglePlacesProvider(
            make_config(
                max_attempts=1,
                circuit_failure_threshold=2,
                circuit_reset_timeout=60.0,
            ),
            client=client,
            sleep=sleep,
        )

        with pytest.raises(ProviderTransientError):
            await provider.search(DiscoveryQuery(text_query="clinics"))
        with pytest.raises(ProviderTransientError):
            await provider.search(DiscoveryQuery(text_query="clinics"))
        with pytest.raises(CircuitOpenError):
            await provider.search(DiscoveryQuery(text_query="clinics"))

    assert len(requests) == 2


def test_config_requires_api_key() -> None:
    with pytest.raises(ValueError):
        GooglePlacesConfig(api_key="")

    with pytest.raises(ValueError):
        GooglePlacesConfig(api_key="key", max_results_per_query=61)


class _FakeProvider(DiscoveryProvider):
    metadata = ProviderMetadata(name="fake", display_name="Fake")

    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        return ProviderPage(provider="fake")


def test_registry_uses_injected_matrix_resolver() -> None:
    calls: list[tuple[str, str]] = []

    def resolver(country: str, niche: str) -> list[str]:
        calls.append((country, niche))
        return ["fake"] if (country == "AE" and niche == "CLINICS") else []

    registry = ProviderRegistry(resolver=resolver)
    registry.register_provider("fake", _FakeProvider)

    provider = registry.resolve("AE", "CLINICS")
    assert isinstance(provider, _FakeProvider)

    with pytest.raises(UnknownProviderError):
        registry.resolve("US", "SAAS")

    assert calls == [("AE", "CLINICS"), ("US", "SAAS")]


def test_registry_capability_fallback_does_not_imply_matrix() -> None:
    registry = ProviderRegistry()
    registry.register_provider(
        "fake",
        _FakeProvider,
        countries=["AE"],
        niches=["CLINICS"],
    )

    assert isinstance(registry.resolve("AE", "CLINICS"), _FakeProvider)

    with pytest.raises(UnknownProviderError):
        registry.resolve("AE", "SAAS")


def test_registry_rejects_duplicate_names() -> None:
    registry = ProviderRegistry()
    registry.register_provider("fake", _FakeProvider)

    with pytest.raises(ProviderRegistrationError):
        registry.register_provider("fake", _FakeProvider)
