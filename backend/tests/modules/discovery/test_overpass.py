"""Unit tests for the OpenStreetMap Overpass discovery provider."""

from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest

from app.modules.discovery import (
    CircuitOpenError,
    DiscoveryQuery,
    OverpassConfig,
    OverpassProvider,
    ProviderInvalidRequestError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderTransientError,
    build_default_registry,
    prepare_business_persistence,
)
from app.modules.discovery.providers.overpass import build_overpass_ql


def _mock_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _noop_sleep(_seconds: float) -> None:
    return None


@pytest.mark.parametrize(
    ("niche", "expected_fragment"),
    [
        ("CLINICS", 'amenity"~"^(clinic|doctors|dentist|hospital)$"'),
        ("REAL_ESTATE", 'office"~"^(estate_agent|property_management'),
        ("B2B_AGENCIES", 'advertising_agency|consulting|it|company'),
        ("SAAS", 'office"~"^(it|software|tech|telecommunication|company)$"'),
    ],
)
def test_build_overpass_ql_covers_all_matrix_niches(
    niche: str, expected_fragment: str
) -> None:
    ql = build_overpass_ql(
        niche=niche,
        latitude=25.28545,
        longitude=51.53104,
        radius_m=10_000,
        limit=25,
        timeout_seconds=15,
    )

    assert "[out:json][timeout:15];" in ql
    assert expected_fragment in ql
    assert "(around:10000,25.28545,51.53104);" in ql
    assert "out center tags 25;" in ql


@pytest.mark.asyncio
async def test_overpass_normalizes_nodes_ways_phones_websites_and_addresses() -> None:
    captured: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request.content.decode())
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 101,
                        "lat": 25.2854,
                        "lon": 51.5310,
                        "tags": {
                            "name": "Al Noor Dental Clinic",
                            "amenity": "dentist",
                            "website": "www.alnoorclinic.qa",
                            "phone": "44123456; +974 5512 3456",
                            "addr:street": "Al Sadd St",
                            "addr:city": "Doha",
                        },
                    },
                    {
                        "type": "way",
                        "id": 202,
                        "center": {"lat": 25.2911, "lon": 51.5222},
                        "tags": {
                            "name:en": "Gulf Care Medical",
                            "healthcare": "clinic",
                            "contact:website": "https://gulfcare.qa/contact",
                            "contact:whatsapp": "+974 3311 2233",
                            "addr:full": "Building 12, West Bay, Doha",
                        },
                    },
                    {
                        "type": "node",
                        "id": 303,
                        "lat": 25.28,
                        "lon": 51.53,
                        "tags": {"amenity": "clinic"},
                    },
                ]
            },
        )

    provider = OverpassProvider(
        OverpassConfig(min_request_interval_seconds=0),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )
    query = DiscoveryQuery(
        text_query="dental clinic",
        country="QA",
        niche="CLINICS",
        city="Doha",
        city_geoname_id=290030,
        latitude=25.2854,
        longitude=51.5310,
        radius_m=8000,
    )

    page = await provider.search(query)

    assert len(captured) == 1
    assert page.provider == "osm"
    assert page.raw_result_count == 3
    assert len(page.candidates) == 2

    first, second = page.candidates
    assert first.name == "Al Noor Dental Clinic"
    assert first.source == "osm"
    assert first.place_id is None
    assert first.external_ref == "node/101"
    assert first.website_url == "https://www.alnoorclinic.qa"
    assert first.canonical_domain == "alnoorclinic.qa"
    assert first.phone_e164 == "+97455123456"
    assert first.address == "Al Sadd St, Doha"
    assert first.maps_url == "https://www.openstreetmap.org/node/101"

    assert second.name == "Gulf Care Medical"
    assert second.external_ref == "way/202"
    assert second.lat == pytest.approx(25.2911)
    assert second.lng == pytest.approx(51.5222)
    assert second.phone_e164 == "+97433112233"
    assert second.address == "Building 12, West Bay, Doha"

    plan = prepare_business_persistence(
        first, country="QA", niche="CLINICS", city="Doha", city_geoname_id=290030
    )
    assert plan.can_persist is True
    assert plan.blockers == ()


@pytest.mark.asyncio
async def test_overpass_deduplicates_spatial_lookup_across_synonym_keywords() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 1,
                        "lat": 25.2,
                        "lon": 55.2,
                        "tags": {"name": "Dubai Care Clinic", "website": "https://dubaicare.ae"},
                    }
                ]
            },
        )

    provider = OverpassProvider(
        OverpassConfig(min_request_interval_seconds=0),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )

    page1 = await provider.search(
        DiscoveryQuery(
            text_query="clinic",
            country="AE",
            niche="CLINICS",
            city="Dubai",
            latitude=25.2048,
            longitude=55.2708,
            radius_m=5000,
        )
    )
    page2 = await provider.search(
        DiscoveryQuery(
            text_query="dental clinic",
            country="AE",
            niche="CLINICS",
            city="Dubai",
            latitude=25.2048,
            longitude=55.2708,
            radius_m=5000,
        )
    )

    assert calls == 1
    assert len(page1.candidates) == 1
    assert page2.candidates == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status_code", "expected_exc"),
    [
        (429, ProviderRateLimitError),
        (504, ProviderTimeoutError),
        (503, ProviderTransientError),
        (400, ProviderInvalidRequestError),
    ],
)
async def test_overpass_maps_http_errors_and_trips_circuit_breaker(
    status_code: int, expected_exc: type[Exception]
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers={"Retry-After": "2"})

    provider = OverpassProvider(
        OverpassConfig(
            max_attempts=1,
            min_request_interval_seconds=0,
            circuit_failure_threshold=1,
            circuit_reset_timeout=60,
        ),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )
    query = DiscoveryQuery(
        text_query="clinic",
        country="AE",
        niche="CLINICS",
        latitude=25.2,
        longitude=55.2,
    )

    with pytest.raises(expected_exc):
        await provider.search(query)

    with pytest.raises(CircuitOpenError):
        await provider.search(query)


@pytest.mark.asyncio
async def test_overpass_requires_coordinates_and_rejects_malformed_json() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    provider = OverpassProvider(
        OverpassConfig(max_attempts=1, min_request_interval_seconds=0),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )

    with pytest.raises(ProviderInvalidRequestError):
        await provider.search(
            DiscoveryQuery(text_query="clinic", country="AE", niche="CLINICS")
        )

    with pytest.raises(ProviderResponseError):
        await provider.search(
            DiscoveryQuery(
                text_query="clinic",
                country="AE",
                niche="CLINICS",
                latitude=25.2,
                longitude=55.2,
            )
        )


def test_build_default_registry_respects_config_and_key_presence() -> None:
    auto_no_key = build_default_registry(
        settings_obj=SimpleNamespace(
            DISCOVERY_PROVIDERS="auto",
            GOOGLE_PLACES_API_KEY="",
            OVERPASS_API_URL="https://overpass-api.de/api/interpreter",
        )
    )
    assert auto_no_key.names == ("osm",)

    auto_with_key = build_default_registry(
        settings_obj=SimpleNamespace(
            DISCOVERY_PROVIDERS="auto",
            GOOGLE_PLACES_API_KEY="google-test-key",
            OVERPASS_API_URL="https://overpass-api.de/api/interpreter",
        )
    )
    assert auto_with_key.names == ("google_places", "osm")

    google_only = build_default_registry(
        settings_obj=SimpleNamespace(
            DISCOVERY_PROVIDERS="google_places",
            GOOGLE_PLACES_API_KEY="google-test-key",
            OVERPASS_API_URL="https://overpass-api.de/api/interpreter",
        )
    )
    assert google_only.names == ("google_places",)

    osm_only = build_default_registry(
        settings_obj=SimpleNamespace(
            DISCOVERY_PROVIDERS="osm",
            GOOGLE_PLACES_API_KEY="google-test-key",
            OVERPASS_API_URL="https://overpass-api.de/api/interpreter",
        )
    )
    assert osm_only.names == ("osm",)


@pytest.mark.asyncio
async def test_overpass_fails_over_to_mirror_on_502() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if "primary.example" in str(request.url):
            return httpx.Response(502)
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 77,
                        "lat": 25.2,
                        "lon": 55.2,
                        "tags": {"name": "Mirror Clinic", "website": "https://mirror.ae"},
                    }
                ]
            },
        )

    provider = OverpassProvider(
        OverpassConfig(
            base_url="https://primary.example/api/interpreter",
            fallback_urls=("https://mirror.example/api/interpreter",),
            min_request_interval_seconds=0,
            retry_base_delay=0,
            retry_jitter=0,
            max_attempts=3,
        ),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )

    page = await provider.search(
        DiscoveryQuery(
            text_query="clinic",
            country="AE",
            niche="CLINICS",
            city="Dubai",
            latitude=25.2,
            longitude=55.2,
        )
    )
    await provider.search(
        DiscoveryQuery(
            text_query="clinic",
            country="QA",
            niche="CLINICS",
            city="Doha",
            latitude=25.28,
            longitude=51.53,
        )
    )

    assert requested_urls == [
        "https://primary.example/api/interpreter",
        "https://mirror.example/api/interpreter",
        "https://mirror.example/api/interpreter",
    ]
    assert [c.name for c in page.candidates] == ["Mirror Clinic"]


@pytest.mark.asyncio
async def test_overpass_fails_over_on_html_200_error_page() -> None:
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if "primary.example" in str(request.url):
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=utf-8"},
                text="<html><body>OSM3S Response Error</body></html>",
            )
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 88,
                        "lat": 25.2,
                        "lon": 55.2,
                        "tags": {"name": "Healthy Mirror Realty", "website": "https://healthy.ae"},
                    }
                ]
            },
        )

    provider = OverpassProvider(
        OverpassConfig(
            base_url="https://primary.example/api/interpreter",
            fallback_urls=("https://healthy.example/api/interpreter",),
            min_request_interval_seconds=0,
            retry_base_delay=0,
            retry_jitter=0,
            max_attempts=3,
        ),
        client=_mock_client(handler),
        sleep=_noop_sleep,
    )

    page = await provider.search(
        DiscoveryQuery(
            text_query="real estate",
            country="AE",
            niche="REAL_ESTATE",
            city="Dubai",
            latitude=25.2,
            longitude=55.2,
        )
    )

    assert requested_urls == [
        "https://primary.example/api/interpreter",
        "https://healthy.example/api/interpreter",
    ]
    assert [c.name for c in page.candidates] == ["Healthy Mirror Realty"]
