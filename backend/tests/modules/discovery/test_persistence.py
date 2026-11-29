"""Tests for policy-gated business persistence. OWNER: Huzaifa."""

from __future__ import annotations

import pytest

from app.modules.discovery import repository
from app.modules.discovery.dedup import (
    ExistingBusiness,
    SuppressionEntry,
    suppression_hash,
)
from app.modules.discovery.persistence import (
    BusinessPersistenceStatus,
    persist_business_candidate,
    prepare_business_persistence,
)
from app.modules.discovery.schemas import Candidate

_BUSINESS_ONE = "11111111-1111-1111-1111-111111111111"
_BUSINESS_TWO = "22222222-2222-2222-2222-222222222222"
_BUSINESS_NEW = "33333333-3333-3333-3333-333333333333"


class FakeTransaction:
    def __init__(self, connection: "FakeConnection") -> None:
        self.connection = connection

    async def __aenter__(self) -> "FakeConnection":
        self.connection.transaction_entered += 1
        return self.connection

    async def __aexit__(self, *args) -> None:
        self.connection.transaction_exited += 1


class FakeConnection:
    def __init__(self) -> None:
        self.transaction_entered = 0
        self.transaction_exited = 0

    def transaction(self) -> FakeTransaction:
        return FakeTransaction(self)


def _candidate(**overrides) -> Candidate:
    values = {
        "name": "Acme Clinic",
        "source": "google_places",
        "place_id": "places/abc",
    }
    values.update(overrides)
    return Candidate(**values)


def _patch_repository(
    monkeypatch,
    *,
    suppression: tuple[SuppressionEntry, ...] = (),
    existing: tuple[ExistingBusiness, ...] = (),
    insert_result: str | None = None,
    insert_error: Exception | None = None,
    conflict: tuple[ExistingBusiness, ...] = (),
) -> dict:
    calls: dict = {}

    async def fake_suppression(conn, candidate):
        calls["suppression_candidate"] = candidate
        return list(suppression)

    async def fake_find(conn, candidate, *, include_external_ref=True):
        calls["find_candidate"] = candidate
        calls["include_external_ref"] = include_external_ref
        return list(existing)

    async def fake_insert(conn, **kwargs):
        calls["insert"] = kwargs
        if insert_error is not None:
            raise insert_error
        return insert_result

    async def fake_conflict(conn, **kwargs):
        calls["conflict"] = kwargs
        return list(conflict)

    monkeypatch.setattr(repository, "load_suppression_entries", fake_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", fake_find)
    monkeypatch.setattr(repository, "insert_business_if_absent", fake_insert)
    monkeypatch.setattr(repository, "find_businesses_by_strong_identity", fake_conflict)
    return calls


@pytest.mark.asyncio
async def test_google_existing_place_id_is_reused_without_insert(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        existing=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                place_id="places/abc",
                external_ref="places/abc",
                source="google_places",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(external_ref="places/abc", website_url="https://acme.example"),
        country="AE",
        niche="CLINICS",
        city="Dubai",
    )

    assert outcome.status is BusinessPersistenceStatus.EXISTING
    assert outcome.business_id == _BUSINESS_ONE
    assert outcome.can_inspect is True
    assert "insert" not in calls
    assert calls["include_external_ref"] is False
    assert calls["find_candidate"].external_ref is None


@pytest.mark.asyncio
async def test_google_new_candidate_is_persisted_with_permanent_place_id(
    monkeypatch,
) -> None:
    calls = _patch_repository(monkeypatch, insert_result=_BUSINESS_NEW)

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(
            external_ref="places/abc",
            website_url="https://acme.example",
            phone_e164="+971501234567",
            address="1 Main Street",
            lat=25.1,
            lng=55.2,
            maps_url="https://maps.example/acme",
        ),
        country="AE",
        niche="CLINICS",
        city="Dubai",
        city_geoname_id=292223,
    )

    assert outcome.status is BusinessPersistenceStatus.CREATED
    assert outcome.business_id == _BUSINESS_NEW
    assert outcome.can_inspect is True
    assert outcome.blockers == ()
    assert calls["find_candidate"].external_ref is None
    assert calls["include_external_ref"] is False
    assert calls["insert"] == {
        "name": "Acme Clinic",
        "source": "google_places",
        "country": "AE",
        "niche": "CLINICS",
        "place_id": "places/abc",
        "canonical_domain": "acme.example",
        "external_ref": None,
        "website_url": "https://acme.example",
        "phone_e164": "+971501234567",
        "city": "Dubai",
        "city_geoname_id": 292223,
        "address": "1 Main Street",
        "lat": 25.1,
        "lng": 55.2,
        "maps_url": "https://maps.example/acme",
    }


@pytest.mark.asyncio
async def test_google_new_candidate_with_missing_optional_fields_is_persisted(
    monkeypatch,
) -> None:
    calls = _patch_repository(monkeypatch, insert_result=_BUSINESS_NEW)

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.CREATED
    assert outcome.business_id == _BUSINESS_NEW
    assert calls["insert"]["place_id"] == "places/abc"
    assert calls["insert"]["external_ref"] is None
    assert calls["insert"]["website_url"] is None
    assert calls["insert"]["phone_e164"] is None
    assert calls["insert"]["canonical_domain"] is None
    assert calls["insert"]["city"] is None
    assert calls["insert"]["city_geoname_id"] is None


@pytest.mark.asyncio
async def test_google_new_candidate_requires_approved_scope(monkeypatch) -> None:
    calls = _patch_repository(monkeypatch)

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(),
        country=None,
        niche=None,
    )

    assert outcome.status is BusinessPersistenceStatus.BLOCKED
    assert outcome.business_id is None
    assert "approved_country_niche_scope_required" in outcome.blockers
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_google_insert_conflict_on_place_id_reuses_existing_business(
    monkeypatch,
) -> None:
    calls = _patch_repository(
        monkeypatch,
        insert_result=None,
        conflict=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                place_id="places/abc",
                source="google_places",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(external_ref="places/abc"),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.EXISTING
    assert outcome.business_id == _BUSINESS_ONE
    assert calls["insert"]["place_id"] == "places/abc"
    assert calls["insert"]["external_ref"] is None
    assert calls["conflict"]["place_id"] == "places/abc"
    assert calls["conflict"]["external_ref"] is None


@pytest.mark.asyncio
async def test_google_insert_error_propagates_and_exits_transaction(monkeypatch) -> None:
    _patch_repository(
        monkeypatch,
        insert_error=RuntimeError("database unavailable"),
    )
    connection = FakeConnection()

    with pytest.raises(RuntimeError, match="database unavailable"):
        await persist_business_candidate(
            connection,
            _candidate(),
            country="AE",
            niche="CLINICS",
        )

    assert connection.transaction_entered == 1
    assert connection.transaction_exited == 1


@pytest.mark.asyncio
async def test_google_phone_only_match_is_unresolved(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        existing=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                phone_e164="+971501234567",
                source="companies_house",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(phone_e164="+971501234567"),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.UNRESOLVED
    assert outcome.match_kind.value == "phone_only"
    assert outcome.business_id is None
    assert outcome.matched_business_ids == (_BUSINESS_ONE,)
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_google_ambiguous_strong_match_is_unresolved(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        existing=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                canonical_domain="acme.example",
                source="companies_house",
            ),
            ExistingBusiness(
                business_id=_BUSINESS_TWO,
                canonical_domain="acme.example",
                source="yelp",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(website_url="https://acme.example"),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.UNRESOLVED
    assert outcome.match_kind.value == "ambiguous"
    assert set(outcome.matched_business_ids) == {_BUSINESS_ONE, _BUSINESS_TWO}
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_suppressed_candidate_short_circuits_matching_and_insert(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        suppression=(
            SuppressionEntry(
                "PLACE_ID",
                suppression_hash("PLACE_ID", "places/abc"),
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        _candidate(),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.SUPPRESSED
    assert outcome.business_id is None
    assert "find_candidate" not in calls
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_non_google_candidate_creates_business_with_approved_scope(
    monkeypatch,
) -> None:
    calls = _patch_repository(monkeypatch, insert_result=_BUSINESS_NEW)
    candidate = Candidate(
        name="Acme Ltd",
        source="Companies_House",
        external_ref="CH-123",
        website_url="https://www.acme.example/contact",
        phone="+971 50 123 4567",
        address="1 Main Street",
        country="US",
        city="Candidate City",
        niche="CLINICS",
        lat=25.1,
        lng=55.2,
        maps_url="https://maps.example/acme",
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        candidate,
        country="ae",
        niche="real_estate",
        city=" Dubai ",
        city_geoname_id=292223,
    )

    assert outcome.status is BusinessPersistenceStatus.CREATED
    assert outcome.business_id == _BUSINESS_NEW
    assert outcome.created is True
    assert calls["insert"] == {
        "name": "Acme Ltd",
        "source": "companies_house",
        "country": "AE",
        "niche": "REAL_ESTATE",
        "place_id": None,
        "canonical_domain": "acme.example",
        "external_ref": "CH-123",
        "website_url": "https://www.acme.example/contact",
        "phone_e164": "+971501234567",
        "city": "Dubai",
        "city_geoname_id": 292223,
        "address": "1 Main Street",
        "lat": 25.1,
        "lng": 55.2,
        "maps_url": "https://maps.example/acme",
    }


@pytest.mark.asyncio
async def test_non_google_phone_only_match_is_unresolved(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        existing=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                phone_e164="+971501234567",
                source="companies_house",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        Candidate(
            name="Acme",
            source="companies_house",
            phone_e164="+971501234567",
        ),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.UNRESOLVED
    assert outcome.match_kind.value == "phone_only"
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_non_google_phone_only_new_candidate_is_blocked(monkeypatch) -> None:
    calls = _patch_repository(monkeypatch)

    outcome = await persist_business_candidate(
        FakeConnection(),
        Candidate(
            name="Acme",
            source="companies_house",
            phone_e164="+971501234567",
        ),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.BLOCKED
    assert "candidate_requires_strong_identity_for_creation" in outcome.blockers
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_missing_approved_scope_blocks_creation(monkeypatch) -> None:
    calls = _patch_repository(monkeypatch)
    candidate = Candidate(
        name="Acme",
        source="companies_house",
        external_ref="CH-123",
        country="US",
        niche="CLINICS",
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        candidate,
        country=None,
        niche=None,
    )

    assert outcome.status is BusinessPersistenceStatus.BLOCKED
    assert "approved_country_niche_scope_required" in outcome.blockers
    assert "insert" not in calls


@pytest.mark.asyncio
async def test_unique_conflict_reuses_existing_business(monkeypatch) -> None:
    calls = _patch_repository(
        monkeypatch,
        insert_result=None,
        conflict=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                canonical_domain="acme.example",
                source="companies_house",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        Candidate(
            name="Acme",
            source="companies_house",
            website_url="https://acme.example",
        ),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.EXISTING
    assert outcome.business_id == _BUSINESS_ONE
    assert calls["conflict"]["canonical_domain"] == "acme.example"
    assert calls["conflict"]["place_id"] is None


@pytest.mark.asyncio
async def test_unique_conflict_with_multiple_businesses_is_unresolved(monkeypatch) -> None:
    _patch_repository(
        monkeypatch,
        insert_result=None,
        conflict=(
            ExistingBusiness(
                business_id=_BUSINESS_ONE,
                canonical_domain="acme.example",
            ),
            ExistingBusiness(
                business_id=_BUSINESS_TWO,
                canonical_domain="acme.example",
            ),
        ),
    )

    outcome = await persist_business_candidate(
        FakeConnection(),
        Candidate(
            name="Acme",
            source="companies_house",
            website_url="https://acme.example",
        ),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.UNRESOLVED
    assert outcome.match_kind.value == "ambiguous"
    assert set(outcome.matched_business_ids) == {_BUSINESS_ONE, _BUSINESS_TWO}


@pytest.mark.asyncio
async def test_unresolved_unique_conflict_is_blocked(monkeypatch) -> None:
    _patch_repository(monkeypatch, insert_result=None, conflict=())

    outcome = await persist_business_candidate(
        FakeConnection(),
        Candidate(
            name="Acme",
            source="companies_house",
            external_ref="CH-123",
        ),
        country="AE",
        niche="CLINICS",
    )

    assert outcome.status is BusinessPersistenceStatus.BLOCKED
    assert "business_unique_conflict_unresolved" in outcome.blockers


def test_google_plan_marks_external_ref_transient_and_keeps_place_id_permanent() -> None:
    plan = prepare_business_persistence(
        _candidate(external_ref="places/abc", website_url="https://acme.example"),
        country="AE",
        niche="CLINICS",
    )

    assert plan.can_persist is True
    assert plan.place_id == "places/abc"
    assert plan.source == "google_places"
    assert plan.blockers == ()
    assert "place_id" not in plan.transient_fields
    assert "external_ref" in plan.transient_fields
    assert "name" not in plan.transient_fields
    assert "website_url" not in plan.transient_fields


def test_google_plan_without_place_id_reports_blocker() -> None:
    plan = prepare_business_persistence(Candidate(name="Acme", source="google_places"))

    assert plan.place_id is None
    assert "candidate_has_no_google_place_id" in plan.blockers


def test_non_google_plan_requires_approved_scope_and_strong_identity() -> None:
    candidate = Candidate(
        name="Acme",
        source="companies_house",
        external_ref="CH-123",
        country="US",
        niche="CLINICS",
    )

    without_scope = prepare_business_persistence(candidate)
    with_scope = prepare_business_persistence(
        candidate,
        country="ae",
        niche="real_estate",
        city=" Dubai ",
        city_geoname_id=292223,
    )

    assert without_scope.can_persist is False
    assert without_scope.country is None
    assert without_scope.niche is None
    assert "approved_country_niche_scope_required" in without_scope.blockers
    assert with_scope.can_persist is True
    assert with_scope.country == "AE"
    assert with_scope.niche == "REAL_ESTATE"
    assert with_scope.city == "Dubai"
    assert with_scope.city_geoname_id == 292223
    assert with_scope.blockers == ()


def test_non_google_plan_does_not_use_candidate_scope_as_fallback() -> None:
    plan = prepare_business_persistence(
        Candidate(
            name="Acme",
            source="companies_house",
            external_ref="CH-123",
            country="US",
            niche="CLINICS",
            city="Candidate City",
        )
    )

    assert plan.country is None
    assert plan.city is None
    assert plan.niche is None
