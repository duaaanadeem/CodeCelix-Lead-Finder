"""Unit tests for the read-only discovery repository. OWNER: Huzaifa."""

from __future__ import annotations

import pytest

from app.modules.discovery import repository, service
from app.modules.discovery.dedup import (
    ExistingBusiness,
    MatchKind,
    SuppressionEntry,
    suppression_hash,
)
from app.modules.discovery.schemas import Candidate


class FakeConnection:
    def __init__(self, rows=()) -> None:
        self.rows = list(rows)
        self.calls: list[tuple[str, tuple]] = []

    async def fetch(self, query: str, *args):
        self.calls.append((query, args))
        return list(self.rows)


@pytest.mark.asyncio
async def test_load_enabled_keywords_maps_rows() -> None:
    conn = FakeConnection(
        [
            {
                "niche": "CLINICS",
                "language": "en",
                "keyword": "clinic",
                "applies_to_countries": None,
            },
            {
                "niche": "CLINICS",
                "language": "ar",
                "keyword": "عيادة",
                "applies_to_countries": ["AE", "SA"],
            },
        ]
    )

    keywords = await repository.load_enabled_keywords(conn, "CLINICS")

    assert [keyword.keyword for keyword in keywords] == ["clinic", "عيادة"]
    assert keywords[1].applies_to_countries == ("AE", "SA")
    assert conn.calls[0][1] == ("CLINICS",)
    assert "where niche = $1 and enabled" in conn.calls[0][0]


@pytest.mark.asyncio
async def test_find_matching_businesses_normalizes_and_maps_rows() -> None:
    conn = FakeConnection(
        [
            {
                "business_id": "11111111-1111-1111-1111-111111111111",
                "place_id": "places/abc",
                "canonical_domain": "acme.ae",
                "external_ref": "places/abc",
                "source": "google_places",
                "phone_e164": "+971501234567",
            }
        ]
    )
    candidate = Candidate(
        name="Acme",
        source="Google_Places",
        place_id="places/abc",
        external_ref="places/abc",
        website_url="https://WWW.Acme.AE/contact",
        phone="+971 50 123 4567",
    )

    businesses = await repository.find_matching_businesses(conn, candidate)

    assert businesses == [
        ExistingBusiness(
            business_id="11111111-1111-1111-1111-111111111111",
            place_id="places/abc",
            canonical_domain="acme.ae",
            external_ref="places/abc",
            source="google_places",
            phone_e164="+971501234567",
        )
    ]
    assert conn.calls[0][1] == (
        "places/abc",
        "acme.ae",
        "places/abc",
        "google_places",
        "+971501234567",
    )


@pytest.mark.asyncio
async def test_find_matching_businesses_without_keys_skips_database() -> None:
    conn = FakeConnection()

    businesses = await repository.find_matching_businesses(
        conn,
        Candidate(name="Orphan", source="google_places"),
    )

    assert businesses == []
    assert conn.calls == []


@pytest.mark.asyncio
async def test_load_suppression_entries_uses_normalized_hashes() -> None:
    domain_hash = suppression_hash("DOMAIN", "acme.ae")
    phone_hash = suppression_hash("PHONE", "+971501234567")
    place_hash = suppression_hash("PLACE_ID", "places/abc")
    conn = FakeConnection(
        [
            {"kind": "DOMAIN", "value_hash": domain_hash},
            {"kind": "PHONE", "value_hash": phone_hash},
        ]
    )
    candidate = Candidate(
        name="Acme",
        source="google_places",
        place_id="places/abc",
        website_url="https://www.acme.ae",
        phone="+971 50 123 4567",
    )

    entries = await repository.load_suppression_entries(conn, candidate)

    assert [entry.kind for entry in entries] == ["DOMAIN", "PHONE"]
    assert conn.calls[0][1] == (
        ["PLACE_ID", "DOMAIN", "PHONE"],
        [place_hash, domain_hash, phone_hash],
    )


@pytest.mark.asyncio
async def test_load_suppression_entries_without_keys_skips_database() -> None:
    conn = FakeConnection()

    entries = await repository.load_suppression_entries(
        conn,
        Candidate(name="Orphan", source="google_places"),
    )

    assert entries == []
    assert conn.calls == []


@pytest.mark.asyncio
async def test_assess_candidate_short_circuits_when_suppressed(monkeypatch) -> None:
    calls: list[str] = []
    place_hash = suppression_hash("PLACE_ID", "places/abc")

    async def fake_suppression(conn, candidate):
        calls.append("suppression")
        return [SuppressionEntry("PLACE_ID", place_hash)]

    async def fake_businesses(conn, candidate):
        calls.append("businesses")
        return []

    monkeypatch.setattr(repository, "load_suppression_entries", fake_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", fake_businesses)

    candidate = Candidate(name="Acme", source="google_places", place_id="places/abc")
    assessment = await service.assess_candidate(None, candidate)

    assert assessment.is_suppressed is True
    assert assessment.dedup is None
    assert calls == ["suppression"]


@pytest.mark.asyncio
async def test_assess_candidates_preserves_order_and_marks_new(monkeypatch) -> None:
    async def fake_suppression(conn, candidate):
        return []

    async def fake_businesses(conn, candidate):
        return []

    monkeypatch.setattr(repository, "load_suppression_entries", fake_suppression)
    monkeypatch.setattr(repository, "find_matching_businesses", fake_businesses)

    first = Candidate(name="One", source="google_places", place_id="p1")
    second = Candidate(name="Two", source="google_places", place_id="p2")

    assessments = await service.assess_candidates(None, [first, second])

    assert [item.candidate for item in assessments] == [first, second]
    assert all(item.is_new for item in assessments)

class FakeWriteConnection:
    def __init__(self, *, fetchrow_result=None, execute_status="DELETE 1") -> None:
        self.fetchrow_result = fetchrow_result
        self.execute_status = execute_status
        self.fetchrow_calls: list[tuple[str, tuple]] = []
        self.execute_calls: list[tuple[str, tuple]] = []

    async def fetchrow(self, query: str, *args):
        self.fetchrow_calls.append((query, args))
        return self.fetchrow_result

    async def execute(self, query: str, *args):
        self.execute_calls.append((query, args))
        return self.execute_status


@pytest.mark.asyncio
async def test_create_suppression_entry_hashes_value_and_returns_created() -> None:
    conn = FakeWriteConnection(fetchrow_result={"id": 1})

    created = await repository.create_suppression_entry(
        conn,
        "domain",
        "https://WWW.Acme.AE/contact",
        reason="request",
        created_by="11111111-1111-1111-1111-111111111111",
    )

    assert created is True
    assert conn.fetchrow_calls[0][1] == (
        "DOMAIN",
        suppression_hash("DOMAIN", "acme.ae"),
        "request",
        "11111111-1111-1111-1111-111111111111",
    )
    assert "on conflict (kind, value_hash) do nothing" in conn.fetchrow_calls[0][0]


@pytest.mark.asyncio
async def test_create_suppression_entry_duplicate_returns_false() -> None:
    conn = FakeWriteConnection(fetchrow_result=None)

    created = await repository.add_suppression_entry(conn, "PHONE", "+971 50 123 4567")

    assert created is False


@pytest.mark.asyncio
async def test_create_suppression_entry_rejects_unusable_value() -> None:
    conn = FakeWriteConnection()

    with pytest.raises(ValueError):
        await repository.create_suppression_entry(conn, "EMAIL", "not-an-email")


@pytest.mark.asyncio
async def test_delete_suppression_entry_uses_normalized_hash() -> None:
    conn = FakeWriteConnection(execute_status="DELETE 1")

    deleted = await repository.delete_suppression_entry(conn, "PLACE_ID", " places/abc ")

    assert deleted is True
    assert conn.execute_calls[0][1] == (
        "PLACE_ID",
        suppression_hash("PLACE_ID", "places/abc"),
    )


@pytest.mark.asyncio
async def test_delete_missing_suppression_entry_returns_false() -> None:
    conn = FakeWriteConnection(execute_status="DELETE 0")

    deleted = await repository.remove_suppression_entry(conn, "DOMAIN", "missing.example")

    assert deleted is False


@pytest.mark.asyncio
async def test_find_matching_businesses_can_ignore_external_ref() -> None:
    conn = FakeConnection()

    await repository.find_matching_businesses(
        conn,
        Candidate(
            name="Acme",
            source="google_places",
            place_id="places/abc",
            external_ref="places/abc",
        ),
        include_external_ref=False,
    )

    assert conn.calls[0][1] == (
        "places/abc",
        None,
        None,
        "google_places",
        None,
    )


@pytest.mark.asyncio
async def test_find_businesses_by_strong_identity_excludes_phone() -> None:
    conn = FakeConnection(
        [
            {
                "business_id": "11111111-1111-1111-1111-111111111111",
                "place_id": None,
                "canonical_domain": "acme.example",
                "external_ref": "CH-1",
                "source": "companies_house",
                "phone_e164": "+971501234567",
            }
        ]
    )

    businesses = await repository.find_businesses_by_strong_identity(
        conn,
        canonical_domain="https://WWW.Acme.Example/path",
        source="Companies_House",
        external_ref=" CH-1 ",
    )

    assert [business.business_id for business in businesses] == [
        "11111111-1111-1111-1111-111111111111"
    ]
    assert conn.calls[0][1] == (
        None,
        "acme.example",
        "CH-1",
        "companies_house",
    )
    assert "phone_e164 = $5" not in conn.calls[0][0]


@pytest.mark.asyncio
async def test_insert_business_if_absent_normalizes_and_returns_id() -> None:
    conn = FakeWriteConnection(
        fetchrow_result={"business_id": "33333333-3333-3333-3333-333333333333"}
    )

    business_id = await repository.insert_business_if_absent(
        conn,
        name="  Acme   Ltd ",
        source="Companies_House",
        country="ae",
        niche="clinics",
        place_id=" places/abc ",
        canonical_domain="https://WWW.Acme.Example/path",
        external_ref=" CH-1 ",
        website_url="https://WWW.Acme.Example/contact",
        phone_e164="+971 50 123 4567",
        city=" Dubai ",
        city_geoname_id=292223,
        address=" 1   Main Street ",
        lat=25.1,
        lng=55.2,
        maps_url="https://maps.example/acme",
    )

    assert business_id == "33333333-3333-3333-3333-333333333333"
    query, args = conn.fetchrow_calls[0]
    assert "on conflict do nothing" in query
    assert args == (
        "Acme Ltd",
        "acme.example",
        "https://WWW.Acme.Example/contact",
        "places/abc",
        "CH-1",
        "companies_house",
        "AE",
        "Dubai",
        292223,
        "CLINICS",
        "+971501234567",
        "1 Main Street",
        25.1,
        55.2,
        "https://maps.example/acme",
    )


@pytest.mark.asyncio
async def test_insert_business_if_absent_returns_none_on_unique_conflict() -> None:
    conn = FakeWriteConnection(fetchrow_result=None)

    business_id = await repository.insert_business_if_absent(
        conn,
        name="Acme",
        source="companies_house",
        country="AE",
        niche="CLINICS",
        external_ref="CH-1",
    )

    assert business_id is None


@pytest.mark.asyncio
async def test_insert_business_if_absent_rejects_invalid_phone() -> None:
    conn = FakeWriteConnection()

    with pytest.raises(ValueError, match="phone_e164"):
        await repository.insert_business_if_absent(
            conn,
            name="Acme",
            source="companies_house",
            country="AE",
            niche="CLINICS",
            external_ref="CH-1",
            phone_e164="050 123 4567",
        )
