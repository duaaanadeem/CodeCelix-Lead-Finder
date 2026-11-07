"""Tests for discovery service orchestration. OWNER: Huzaifa."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.modules.discovery import repository, service
from app.modules.discovery.dedup import (
    ExistingBusiness,
    SuppressionEntry,
    suppression_hash,
)
from app.modules.discovery.fanout import (
    CityRecord,
    FanoutSettings,
    GridSettings,
    KeywordRecord,
)
from app.modules.discovery.market import MarketSnapshot
from app.modules.discovery.providers.base import (
    DiscoveryProvider,
    ProviderMetadata,
    ProviderRateLimitError,
)
from app.modules.discovery.providers.registry import ProviderRegistry
from app.modules.discovery.schemas import Candidate, DiscoveryQuery, ProviderPage


class FakeProvider(DiscoveryProvider):
    metadata = ProviderMetadata(name="fake", display_name="Fake", requires_api_key=False)

    def __init__(self, pages=None, error: Exception | None = None) -> None:
        self.pages = list(pages or [])
        self.error = error
        self.queries: list[DiscoveryQuery] = []
        self.closed = False

    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        if not self.pages:
            return ProviderPage(provider="fake", candidates=[])
        return self.pages.pop(0)

    async def close(self) -> None:
        self.closed = True


def _patch_market_and_keywords(monkeypatch) -> None:
    async def fake_validate(conn, country, niche, city_ids=None, all_cities=False):
        return SimpleNamespace(
            country=country.upper(),
            niche=niche.upper(),
            city_ids=[292223],
            all_cities=all_cities,
        )

    async def fake_load_market(conn, city_ids, country=None):
        return MarketSnapshot(
            cities=(CityRecord(292223, "AE", "Dubai", 25.08, 55.14),),
            districts=(),
        )

    async def fake_keywords(conn, niche):
        return [KeywordRecord("CLINICS", "en", "clinic")]

    monkeypatch.setattr(service, "validate_market_scope", fake_validate)
    monkeypatch.setattr(service, "load_market_inputs", fake_load_market)
    monkeypatch.setattr(repository, "load_enabled_keywords", fake_keywords)


def _registry(provider: FakeProvider) -> ProviderRegistry:
    registry = ProviderRegistry()
    registry.register_provider("fake", lambda: provider)
    return registry


@pytest.mark.asyncio
async def test_run_discovery_integrates_registry_provider_and_assessments(
    monkeypatch,
) -> None:
    _patch_market_and_keywords(monkeypatch)
    provider = FakeProvider(
        pages=[
            ProviderPage(
                provider="fake",
                candidates=[
                    Candidate(name="One", source="google_places", place_id="p1"),
                    Candidate(name="One duplicate", source="google_places", place_id="p1"),
                    Candidate(name="Existing", source="google_places", place_id="p2"),
                    Candidate(name="Suppressed", source="google_places", place_id="p3"),
                ],
            )
        ]
    )

    async def fake_suppression(conn, candidate):
        if candidate.place_id == "p3":
            return [
                SuppressionEntry(
                    "PLACE_ID",
                    suppression_hash("PLACE_ID", "p3"),
                )
            ]
        return []

    async def fake_businesses(conn, candidate):
        if candidate.place_id == "p2":
            return [ExistingBusiness("business-2", place_id="p2")]
        return []

    monkeypatch.setattr(repository, "load_suppression_entries", fake_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", fake_businesses)

    report = await service.run_discovery(
        None,
        country="ae",
        niche="clinics",
        city_ids=[292223],
        registry=_registry(provider),
        fanout_settings=FanoutSettings(max_queries=10),
    )

    assert report.scope.country == "AE"
    assert report.scope.niche == "CLINICS"
    assert len(report.queries) == 1
    assert report.stats.queries_executed == 1
    assert report.stats.provider_calls == 1
    assert report.stats.raw_results == 0
    assert report.stats.normalized == 4
    assert report.stats.duplicates == 2
    assert report.stats.suppressed == 1
    assert report.stats.stored == 0
    assert len(report.candidates) == 3
    assert [item.candidate.place_id for item in report.new_candidates] == ["p1"]
    assert provider.closed is True
    assert provider.queries[0].text_query == "clinic in Dubai"


@pytest.mark.asyncio
async def test_run_discovery_uses_grid_when_no_districts(monkeypatch) -> None:
    _patch_market_and_keywords(monkeypatch)
    provider = FakeProvider()

    report = await service.run_discovery(
        None,
        country="AE",
        niche="CLINICS",
        city_ids=[292223],
        registry=_registry(provider),
        grid_settings=GridSettings(radius_km=5, tiles_per_axis=2),
    )

    assert len(report.queries) == 4
    assert report.stats.queries_executed == 4
    assert report.stats.provider_calls == 4
    assert all(query.radius_m == 5000 for query in report.queries)
    assert all(query.text_query == "clinic in Dubai" for query in report.queries)


@pytest.mark.asyncio
async def test_run_discovery_returns_structured_provider_errors(monkeypatch) -> None:
    _patch_market_and_keywords(monkeypatch)
    provider = FakeProvider(
        error=ProviderRateLimitError(
            "quota exceeded",
            provider="fake",
            status_code=429,
            retry_after=10,
        )
    )

    report = await service.run_discovery(
        None,
        country="AE",
        niche="CLINICS",
        city_ids=[292223],
        registry=_registry(provider),
    )

    assert report.stats.provider_calls == 0
    assert report.stats.normalized == 0
    assert report.candidates == ()
    assert len(report.errors) == 1
    assert report.errors[0].provider == "fake"
    assert report.errors[0].error_type == "ProviderRateLimitError"
    assert report.errors[0].status_code == 429


@pytest.mark.asyncio
async def test_run_discovery_requires_provider_or_registry(monkeypatch) -> None:
    _patch_market_and_keywords(monkeypatch)

    with pytest.raises(ValueError):
        await service.run_discovery(
            None,
            country="AE",
            niche="CLINICS",
            city_ids=[292223],
        )


def test_build_google_places_registry_uses_injected_key() -> None:
    registry = service.build_google_places_registry(api_key="test-key")
    assert registry.names == ("google_places",)

    with pytest.raises(ValueError):
        service.build_google_places_registry(
            settings_obj=SimpleNamespace(GOOGLE_PLACES_API_KEY=None)
        )
