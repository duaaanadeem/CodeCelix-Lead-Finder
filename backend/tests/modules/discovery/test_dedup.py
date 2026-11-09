"""Unit tests for pure discovery deduplication and suppression matching."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import pytest

from app.modules.discovery.dedup import (
    ExistingBusiness,
    MatchKind,
    SuppressionEntry,
    SuppressionKind,
    match_candidate,
    match_suppression,
    suppression_hash,
    suppression_key,
)
from app.modules.discovery.schemas import Candidate


@dataclass(frozen=True)
class _CandidateStub:
    place_id: str | None = None
    external_ref: str | None = None
    canonical_domain: str | None = None
    website_url: str | None = None
    source: str = "google_places"
    phone_e164: str | None = None


def _candidate(**overrides) -> Candidate:
    overrides.setdefault("name", "Acme Clinic")
    overrides.setdefault("source", "google_places")
    return Candidate(**overrides)


def test_place_id_match() -> None:
    existing = ExistingBusiness(
        "b1",
        place_id="places/abc",
        canonical_domain="acme.ae",
        source="google_places",
    )

    result = match_candidate(_candidate(place_id="places/abc"), [existing])

    assert result.kind is MatchKind.MATCHED
    assert result.business == existing
    assert result.matches == (existing,)
    assert result.merge_allowed is True
    assert [match.key for match in result.key_matches] == ["place_id"]


def test_canonical_domain_match() -> None:
    existing = ExistingBusiness("b1", canonical_domain="acme.ae")

    result = match_candidate(
        _candidate(website_url="https://WWW.Acme.AE/contact"),
        [existing],
    )

    assert result.kind is MatchKind.MATCHED
    assert result.business == existing
    assert [match.key for match in result.key_matches] == ["canonical_domain"]


def test_external_reference_match_requires_the_same_source() -> None:
    existing = ExistingBusiness(
        "b1",
        external_ref="12345678",
        source="companies_house",
    )

    matched = match_candidate(
        _candidate(source="companies_house", external_ref="12345678"),
        [existing],
    )
    assert matched.kind is MatchKind.MATCHED
    assert matched.business == existing

    different_source = match_candidate(
        _candidate(source="google_places", external_ref="12345678"),
        [existing],
    )
    assert different_source.kind is MatchKind.NEW


def test_phone_only_match_is_not_automatically_merged() -> None:
    existing = ExistingBusiness(
        "b1",
        phone_e164="+971501234567",
        canonical_domain="acme.ae",
    )

    result = match_candidate(
        _candidate(phone_e164="+971 50 123 4567"),
        [existing],
    )

    assert result.kind is MatchKind.PHONE_ONLY
    assert result.business == existing
    assert result.merge_allowed is False
    assert [match.key for match in result.key_matches] == ["phone"]


def test_shared_phone_is_ambiguous() -> None:
    first = ExistingBusiness("b1", phone_e164="+971501234567")
    second = ExistingBusiness("b2", phone_e164="+971501234567")

    result = match_candidate(
        _candidate(phone="+971501234567"),
        [first, second],
    )

    assert result.kind is MatchKind.AMBIGUOUS
    assert result.business is None
    assert result.matches == (first, second)
    assert result.merge_allowed is False


def test_conflicting_strong_keys_are_ambiguous() -> None:
    place_match = ExistingBusiness("b1", place_id="places/abc")
    domain_match = ExistingBusiness("b2", canonical_domain="acme.ae")

    result = match_candidate(
        _candidate(
            place_id="places/abc",
            website_url="https://acme.ae",
        ),
        [place_match, domain_match],
    )

    assert result.kind is MatchKind.AMBIGUOUS
    assert result.business is None
    assert result.matches == (place_match, domain_match)
    assert [match.key for match in result.key_matches] == [
        "place_id",
        "canonical_domain",
    ]


def test_phone_conflict_with_a_strong_match_is_ambiguous() -> None:
    strong_match = ExistingBusiness("b1", place_id="places/abc")
    phone_match = ExistingBusiness("b2", phone_e164="+971501234567")

    result = match_candidate(
        _candidate(
            place_id="places/abc",
            phone_e164="+971501234567",
        ),
        [strong_match, phone_match],
    )

    assert result.kind is MatchKind.AMBIGUOUS
    assert result.business is None
    assert result.matches == (strong_match, phone_match)


def test_strong_and_phone_match_on_same_business_is_matched() -> None:
    existing = ExistingBusiness(
        "b1",
        place_id="places/abc",
        phone_e164="+971501234567",
    )

    result = match_candidate(
        _candidate(
            place_id="places/abc",
            phone_e164="+971501234567",
        ),
        [existing],
    )

    assert result.kind is MatchKind.MATCHED
    assert result.business == existing
    assert result.matches == (existing,)


def test_no_usable_keys_and_new_business() -> None:
    orphan = match_candidate(_candidate(), [])
    assert orphan.kind is MatchKind.NO_KEYS
    assert orphan.matches == ()

    unmatched = match_candidate(_candidate(place_id="places/new"), [])
    assert unmatched.kind is MatchKind.NEW
    assert unmatched.matches == ()
    assert unmatched.merge_allowed is False


def test_invalid_phone_is_ignored_for_matching() -> None:
    stub = _CandidateStub(phone_e164="+012345678")

    result = match_candidate(stub, [])

    assert result.kind is MatchKind.NO_KEYS


def test_existing_business_normalizes_injected_values() -> None:
    existing = ExistingBusiness(
        "  b1  ",
        place_id="  places/abc  ",
        canonical_domain="https://WWW.Acme.AE/path",
        external_ref="  ref-1  ",
        source="Google_Places",
        phone_e164="+971 50 123 4567",
    )

    assert existing.business_id == "b1"
    assert existing.place_id == "places/abc"
    assert existing.canonical_domain == "acme.ae"
    assert existing.external_ref == "ref-1"
    assert existing.source == "google_places"
    assert existing.phone_e164 == "+971501234567"

    with pytest.raises(ValueError):
        ExistingBusiness("b2", canonical_domain="not a domain")

    with pytest.raises(ValueError):
        ExistingBusiness("b3", phone_e164="+012345678")


def test_suppression_hash_uses_normalized_values() -> None:
    assert suppression_hash(
        SuppressionKind.DOMAIN, "https://WWW.Acme.AE/path"
    ) == hashlib.sha256(b"acme.ae").hexdigest()
    assert suppression_hash(
        "PHONE", "+971 50 123 4567"
    ) == hashlib.sha256(b"+971501234567").hexdigest()
    assert suppression_hash(
        "EMAIL", "User@Example.COM"
    ) == hashlib.sha256(b"user@example.com").hexdigest()
    assert suppression_hash(
        "PLACE_ID", "  places/abc  "
    ) == hashlib.sha256(b"places/abc").hexdigest()

    assert suppression_hash("DOMAIN", "not a domain") is None
    assert suppression_hash("PHONE", "+012345678") is None
    assert suppression_hash("EMAIL", "not-an-email") is None
    assert suppression_hash("PLACE_ID", "   ") is None
    assert suppression_hash("DOMAIN", None) is None

    assert suppression_key("DOMAIN", "Acme.AE") == (
        "DOMAIN",
        hashlib.sha256(b"acme.ae").hexdigest(),
    )


def test_suppression_matching_by_domain_phone_and_place_id() -> None:
    domain_entry = SuppressionEntry(
        "DOMAIN", suppression_hash("DOMAIN", "https://www.acme.ae")
    )
    phone_entry = SuppressionEntry(
        "PHONE", suppression_hash("PHONE", "+971 50 123 4567")
    )
    place_entry = SuppressionEntry(
        "PLACE_ID", suppression_hash("PLACE_ID", "places/abc")
    )

    domain_result = match_suppression(
        _candidate(website_url="https://acme.ae"),
        [domain_entry],
    )
    assert domain_result.matched is True
    assert domain_result.matches == (domain_entry,)

    phone_result = match_suppression(
        _candidate(phone_e164="+971501234567"),
        [phone_entry],
    )
    assert phone_result.matched is True
    assert phone_result.matches == (phone_entry,)

    place_result = match_suppression(
        _candidate(place_id="places/abc"),
        [place_entry],
    )
    assert place_result.matched is True
    assert place_result.matches == (place_entry,)


def test_suppression_returns_all_matching_entries() -> None:
    domain_entry = SuppressionEntry(
        "DOMAIN", suppression_hash("DOMAIN", "acme.ae")
    )
    phone_entry = SuppressionEntry(
        "PHONE", suppression_hash("PHONE", "+971501234567")
    )
    unrelated = SuppressionEntry(
        "PLACE_ID", suppression_hash("PLACE_ID", "places/other")
    )

    result = match_suppression(
        _candidate(
            website_url="https://acme.ae",
            phone_e164="+971501234567",
            place_id="places/abc",
        ),
        [domain_entry, phone_entry, unrelated],
    )

    assert result.matched is True
    assert result.matches == (domain_entry, phone_entry)


def test_suppression_entry_validation() -> None:
    with pytest.raises(ValueError):
        SuppressionEntry("DOMAIN", "not-a-sha256")

    with pytest.raises(ValueError):
        SuppressionEntry("UNKNOWN", "a" * 64)

    entry = SuppressionEntry("domain", "A" * 64)
    assert entry.kind == "DOMAIN"
    assert entry.value_hash == "a" * 64
