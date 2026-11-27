"""Tests for discovery service orchestration. OWNER: Huzaifa."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID

import pytest

from app.modules.discovery import repository, service
from app.modules.discovery.dedup import (
    DedupResult,
    ExistingBusiness,
    MatchKind,
    SuppressionEntry,
    SuppressionResult,
    suppression_hash,
)
from app.modules.discovery.fanout import (
    CityRecord,
    DiscoveryScope,
    FanoutSettings,
    GridSettings,
    KeywordRecord,
)
from app.modules.discovery.market import MarketSnapshot
from app.modules.discovery.persistence import (
    BusinessPersistenceOutcome,
    BusinessPersistenceStatus,
)
from app.modules.discovery.providers.base import (
    DiscoveryProvider,
    ProviderMetadata,
    ProviderRateLimitError,
)
from app.modules.discovery.providers.registry import ProviderRegistry
from app.modules.discovery.resilience import CircuitOpenError
from app.modules.discovery.schemas import (
    Candidate,
    DiscoveryQuery,
    DiscoveryStats,
    ProviderPage,
)

_JOB_ID = "11111111-1111-1111-1111-111111111111"
_BUSINESS_ONE = "22222222-2222-2222-2222-222222222222"
_BUSINESS_TWO = "33333333-3333-3333-3333-333333333333"
_BUSINESS_THREE = "44444444-4444-4444-4444-444444444444"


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


class _FakeTransaction:
    def __init__(self, connection: "_FakeConnection") -> None:
        self.connection = connection

    async def __aenter__(self) -> "_FakeConnection":
        return self.connection

    async def __aexit__(self, *args) -> None:
        return None


class _FakeConnection:
    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)


def _job_candidate(name: str, **overrides) -> Candidate:
    values = {
        "name": name,
        "source": "companies_house",
        "external_ref": f"REF-{name}",
        "country": "AE",
        "city": "Dubai",
        "niche": "CLINICS",
    }
    values.update(overrides)
    return Candidate(**values)


def _job_assessment(
    candidate: Candidate,
    *,
    existing: ExistingBusiness | None = None,
    suppressed: bool = False,
) -> service.CandidateAssessment:
    suppression = SuppressionResult(())
    if suppressed:
        digest = suppression_hash("PLACE_ID", candidate.place_id)
        assert digest is not None
        suppression = SuppressionResult((SuppressionEntry("PLACE_ID", digest),))

    if existing is not None:
        dedup = DedupResult(
            kind=MatchKind.MATCHED,
            business=existing,
            matches=(existing,),
            key_matches=(),
            reason="matched an existing business",
        )
    else:
        dedup = DedupResult(
            kind=MatchKind.NEW,
            business=None,
            matches=(),
            key_matches=(),
            reason="no existing business matched",
        )
    return service.CandidateAssessment(candidate, suppression, dedup)


def _job_report(
    *assessments: service.CandidateAssessment,
    country: str = "AE",
    niche: str = "CLINICS",
) -> service.DiscoveryReport:
    return service.DiscoveryReport(
        scope=DiscoveryScope(country, niche),
        queries=(),
        candidates=tuple(assessments),
        stats=DiscoveryStats(),
    )


def _patch_job_run(monkeypatch, report: service.DiscoveryReport) -> list[dict]:
    calls: list[dict] = []

    async def fake_run_discovery(*args, **kwargs):
        calls.append({"args": args, "kwargs": kwargs})
        return report

    monkeypatch.setattr(service, "run_discovery", fake_run_discovery)
    return calls


def _patch_job_persistence(
    monkeypatch,
    outcomes: dict[str, BusinessPersistenceOutcome],
) -> list[dict]:
    calls: list[dict] = []

    async def fake_persist(
        conn,
        candidate,
        *,
        country,
        niche,
        city=None,
        city_geoname_id=None,
    ):
        calls.append(
            {
                "candidate": candidate,
                "country": country,
                "niche": niche,
                "city": city,
                "city_geoname_id": city_geoname_id,
            }
        )
        return outcomes[candidate.name]

    monkeypatch.setattr(service, "persist_business_candidate", fake_persist)
    return calls


def _patch_job_repository(
    monkeypatch,
    *,
    existing_by_place: dict[str, tuple[ExistingBusiness, ...]] | None = None,
    insert_result: str | None = None,
    conflict: tuple[ExistingBusiness, ...] = (),
) -> dict:
    calls: dict = {"insert": [], "conflict": []}
    existing_by_place = existing_by_place or {}

    async def fake_suppression(conn, candidate):
        return []

    async def fake_find(conn, candidate, *, include_external_ref=True):
        return list(existing_by_place.get(candidate.place_id, ()))

    async def fake_insert(conn, **kwargs):
        calls["insert"].append(kwargs)
        return insert_result

    async def fake_conflict(conn, **kwargs):
        calls["conflict"].append(kwargs)
        return list(conflict)

    monkeypatch.setattr(repository, "load_suppression_entries", fake_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", fake_find)
    monkeypatch.setattr(repository, "insert_business_if_absent", fake_insert)
    monkeypatch.setattr(repository, "find_businesses_by_strong_identity", fake_conflict)
    return calls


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
async def test_run_discovery_returns_structured_circuit_open_error(monkeypatch) -> None:
    _patch_market_and_keywords(monkeypatch)
    provider = FakeProvider(error=CircuitOpenError("circuit breaker is open"))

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
    assert report.errors[0].error_type == "CircuitOpenError"
    assert report.errors[0].message == "circuit breaker is open"
    assert report.errors[0].status_code is None
    assert provider.closed is True


@pytest.mark.asyncio
async def test_run_discovery_continues_other_providers_after_circuit_open(
    monkeypatch,
) -> None:
    _patch_market_and_keywords(monkeypatch)
    broken = FakeProvider(error=CircuitOpenError("circuit breaker is open"))
    broken.metadata = ProviderMetadata(name="broken", display_name="Broken")
    healthy = FakeProvider(
        pages=[
            ProviderPage(
                provider="healthy",
                candidates=[
                    Candidate(name="Healthy", source="google_places", place_id="p-ok")
                ],
            )
        ]
    )
    healthy.metadata = ProviderMetadata(name="healthy", display_name="Healthy")
    registry = ProviderRegistry()
    registry.register_provider("broken", lambda: broken)
    registry.register_provider("healthy", lambda: healthy)

    async def no_suppression(conn, candidate):
        return []

    async def no_existing_businesses(conn, candidate):
        return []

    monkeypatch.setattr(repository, "load_suppression_entries", no_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", no_existing_businesses)

    report = await service.run_discovery(
        None,
        country="AE",
        niche="CLINICS",
        city_ids=[292223],
        registry=registry,
    )

    assert [item.candidate.name for item in report.new_candidates] == ["Healthy"]
    assert len(report.errors) == 1
    assert report.errors[0].provider == "broken"
    assert report.errors[0].error_type == "CircuitOpenError"
    assert report.stats.provider_calls == 1
    assert broken.queries != []
    assert healthy.queries != []
    assert broken.closed is True
    assert healthy.closed is True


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


@pytest.mark.parametrize("job_id", ["not-a-uuid", "", None])
@pytest.mark.asyncio
async def test_run_discovery_for_job_rejects_invalid_job_id(
    monkeypatch,
    job_id,
) -> None:
    async def fail_discovery(*args, **kwargs):
        raise AssertionError("discovery must not run with an invalid job id")

    monkeypatch.setattr(service, "run_discovery", fail_discovery)

    with pytest.raises(ValueError, match="job_id"):
        await service.run_discovery_for_job(
            None,
            job_id=job_id,
            country="AE",
            niche="CLINICS",
        )


@pytest.mark.asyncio
async def test_run_discovery_for_job_returns_empty_report_and_normalizes_job_id(
    monkeypatch,
) -> None:
    report = _job_report()
    calls = _patch_job_run(monkeypatch, report)
    registry = object()
    fanout_settings = FanoutSettings(max_queries=5)
    grid_settings = GridSettings(radius_km=5, tiles_per_axis=2)

    async def fail_persistence(*args, **kwargs):
        raise AssertionError("empty reports must not persist candidates")

    monkeypatch.setattr(service, "persist_business_candidate", fail_persistence)

    result = await service.run_discovery_for_job(
        None,
        job_id=_JOB_ID,
        country="ae",
        niche="clinics",
        city_ids=[292223],
        all_cities=True,
        registry=registry,
        fanout_settings=fanout_settings,
        grid_settings=grid_settings,
    )

    assert result.job_id == UUID(_JOB_ID)
    assert result.discovery is report
    assert result.candidates == ()
    assert result.business_ids == ()
    assert result.inspection_handoffs == ()
    assert result.inspectable == ()
    assert result.blocked == ()
    assert calls == [
        {
            "args": (None,),
            "kwargs": {
                "country": "ae",
                "niche": "clinics",
                "city_ids": [292223],
                "all_cities": True,
                "registry": registry,
                "provider": None,
                "fanout_settings": fanout_settings,
                "grid_settings": grid_settings,
            },
        }
    ]


@pytest.mark.asyncio
async def test_run_discovery_for_job_processes_every_candidate_in_order(
    monkeypatch,
) -> None:
    created = _job_candidate(
        "Created",
        country="US",
        niche="OTHER",
        city="Dubai",
        city_geoname_id=292223,
    )
    existing = _job_candidate(
        "Existing",
        source="google_places",
        place_id="p-existing",
        external_ref=None,
    )
    suppressed = _job_candidate(
        "Suppressed",
        source="google_places",
        place_id="p-suppressed",
        external_ref=None,
    )
    unresolved = _job_candidate(
        "Unresolved",
        source="google_places",
        place_id="p-unresolved",
        external_ref=None,
    )
    blocked = _job_candidate(
        "Blocked",
        source="google_places",
        place_id="p-blocked",
        external_ref=None,
    )
    existing_business = ExistingBusiness(_BUSINESS_TWO, place_id="p-existing")
    report = _job_report(
        _job_assessment(created),
        _job_assessment(existing, existing=existing_business),
        _job_assessment(suppressed, suppressed=True),
        _job_assessment(unresolved),
        _job_assessment(blocked),
    )
    _patch_job_run(monkeypatch, report)
    calls = _patch_job_persistence(
        monkeypatch,
        {
            "Created": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.CREATED,
                business_id=_BUSINESS_ONE,
            ),
            "Existing": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.EXISTING,
                business_id=_BUSINESS_TWO,
                match_kind=MatchKind.MATCHED,
                matched_business_ids=(_BUSINESS_TWO,),
            ),
            "Suppressed": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.SUPPRESSED,
            ),
            "Unresolved": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.UNRESOLVED,
                match_kind=MatchKind.PHONE_ONLY,
                matched_business_ids=(_BUSINESS_THREE,),
            ),
            "Blocked": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.BLOCKED,
                blockers=("business_persistence_blocked",),
            ),
        },
    )

    result = await service.run_discovery_for_job(
        None,
        job_id=_JOB_ID,
        country="AE",
        niche="CLINICS",
    )

    assert [call["candidate"].name for call in calls] == [
        "Created",
        "Existing",
        "Suppressed",
        "Unresolved",
        "Blocked",
    ]
    assert calls[0]["country"] == "AE"
    assert calls[0]["niche"] == "CLINICS"
    assert calls[0]["city"] == "Dubai"
    assert calls[0]["city_geoname_id"] == 292223
    assert [item.persistence_outcome.status for item in result.candidates] == [
        BusinessPersistenceStatus.CREATED,
        BusinessPersistenceStatus.EXISTING,
        BusinessPersistenceStatus.SUPPRESSED,
        BusinessPersistenceStatus.UNRESOLVED,
        BusinessPersistenceStatus.BLOCKED,
    ]
    assert result.business_ids == (_BUSINESS_ONE, _BUSINESS_TWO)
    assert len(result.inspection_handoffs) == 2
    assert result.inspection_handoffs[0] == {
        "job_id": _JOB_ID,
        "business_id": _BUSINESS_ONE,
        "name": "Created",
        "website_url": None,
        "phone_e164": None,
        "country": "AE",
        "city": "Dubai",
        "niche": "CLINICS",
        "source": "companies_house",
        "discovered_links": [],
    }
    assert result.inspection_handoffs[1]["business_id"] == _BUSINESS_TWO
    assert [item.candidate.name for item in result.inspectable] == [
        "Created",
        "Existing",
    ]
    assert [item.candidate.name for item in result.blocked] == [
        "Suppressed",
        "Unresolved",
        "Blocked",
    ]
    assert result.candidates[-1].blockers == ("business_persistence_blocked",)
    assert result.candidates[0].candidate.country == "US"
    assert result.candidates[0].candidate.niche == "OTHER"


@pytest.mark.asyncio
async def test_run_discovery_for_job_continues_after_handoff_validation_error(
    monkeypatch,
) -> None:
    missing_city = _job_candidate("Missing City", city=None)
    valid = _job_candidate("Valid")
    report = _job_report(
        _job_assessment(missing_city),
        _job_assessment(valid),
    )
    _patch_job_run(monkeypatch, report)
    _patch_job_persistence(
        monkeypatch,
        {
            "Missing City": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.CREATED,
                business_id=_BUSINESS_ONE,
            ),
            "Valid": BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.CREATED,
                business_id=_BUSINESS_TWO,
            ),
        },
    )

    result = await service.run_discovery_for_job(
        None,
        job_id=_JOB_ID,
        country="AE",
        niche="CLINICS",
    )

    failed, succeeded = result.candidates
    assert failed.inspection_handoff is None
    assert failed.handoff_error is not None
    assert "city" in failed.handoff_error.lower()
    assert failed.can_inspect is False
    assert failed.blockers == ("inspection_handoff_invalid",)
    assert succeeded.inspection_handoff is not None
    assert succeeded.can_inspect is True
    assert result.business_ids == (_BUSINESS_ONE, _BUSINESS_TWO)
    assert [handoff["business_id"] for handoff in result.inspection_handoffs] == [
        _BUSINESS_TWO
    ]


@pytest.mark.asyncio
async def test_run_discovery_for_job_persists_new_google_and_reuses_existing_google(
    monkeypatch,
) -> None:
    new_google = _job_candidate(
        "Google New",
        source="google_places",
        place_id="p-new",
        external_ref=None,
    )
    existing_google = _job_candidate(
        "Google Existing",
        source="google_places",
        place_id="p-existing",
        external_ref=None,
    )
    existing_business = ExistingBusiness(_BUSINESS_ONE, place_id="p-existing")
    report = _job_report(
        _job_assessment(new_google),
        _job_assessment(existing_google, existing=existing_business),
    )
    _patch_job_run(monkeypatch, report)
    calls = _patch_job_repository(
        monkeypatch,
        existing_by_place={"p-existing": (existing_business,)},
        insert_result=_BUSINESS_TWO,
    )

    result = await service.run_discovery_for_job(
        _FakeConnection(),
        job_id=_JOB_ID,
        country="AE",
        niche="CLINICS",
    )

    created, reused = result.candidates
    assert created.persistence_outcome.status is BusinessPersistenceStatus.CREATED
    assert created.business_id == _BUSINESS_TWO
    assert created.can_inspect is True
    assert created.inspection_handoff is not None
    assert created.inspection_handoff["business_id"] == _BUSINESS_TWO
    assert created.inspection_handoff["source"] == "google_places"
    assert reused.persistence_outcome.status is BusinessPersistenceStatus.EXISTING
    assert reused.business_id == _BUSINESS_ONE
    assert reused.can_inspect is True
    assert reused.inspection_handoff is not None
    assert reused.inspection_handoff["business_id"] == _BUSINESS_ONE
    assert reused.inspection_handoff["source"] == "google_places"
    assert result.business_ids == (_BUSINESS_TWO, _BUSINESS_ONE)
    assert len(result.inspection_handoffs) == 2
    assert calls["insert"] == [
        {
            "name": "Google New",
            "source": "google_places",
            "country": "AE",
            "niche": "CLINICS",
            "place_id": "p-new",
            "canonical_domain": None,
            "external_ref": None,
            "website_url": None,
            "phone_e164": None,
            "city": "Dubai",
            "city_geoname_id": None,
            "address": None,
            "lat": None,
            "lng": None,
            "maps_url": None,
        }
    ]


def test_job_orchestration_public_exports() -> None:
    import app.modules.discovery as discovery

    assert discovery.DiscoveryJobCandidateResult is service.DiscoveryJobCandidateResult
    assert discovery.DiscoveryJobReport is service.DiscoveryJobReport
    assert discovery.run_discovery_for_job is service.run_discovery_for_job
