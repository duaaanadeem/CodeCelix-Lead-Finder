"""Schema and normalization tests for the discovery module. OWNER: Huzaifa."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.discovery.normalization import (
    clean_http_url,
    normalize_domain,
    normalize_e164,
    normalize_phone_digits,
    normalize_whitespace,
)
from app.modules.discovery.schemas import Candidate, DiscoveryQuery, DiscoveryStats


def test_candidate_derives_domain_and_e164() -> None:
    candidate = Candidate(
        name="  Acme   Clinic  ",
        source="google_places",
        place_id="places/abc",
        website_url="https://WWW.Acme.ae/contact?utm=1",
        phone="+971 (50) 123-4567 ext. 9",
        maps_url="https://maps.google.com/?cid=1",
    )

    assert candidate.name == "Acme Clinic"
    assert candidate.website_url == "https://WWW.Acme.ae/contact?utm=1"
    assert candidate.canonical_domain == "acme.ae"
    assert candidate.phone_e164 == "+971501234567"
    assert candidate.maps_url == "https://maps.google.com/?cid=1"


def test_candidate_normalizes_bare_and_punycode_domains() -> None:
    assert normalize_domain("WWW.Acme.AE.") == "acme.ae"
    assert normalize_domain("https://shop.example.co.uk/path") == "shop.example.co.uk"
    assert normalize_domain("https://münchen.de") == "xn--mnchen-3ya.de"
    assert normalize_domain("not a domain") is None
    assert normalize_domain(None) is None


def test_candidate_keeps_local_phone_but_does_not_guess_country_code() -> None:
    candidate = Candidate(
        name="Local Clinic",
        source="google_places",
        phone="050 123 4567",
    )

    assert candidate.phone == "050 123 4567"
    assert candidate.phone_e164 is None


def test_candidate_handles_missing_optional_fields() -> None:
    candidate = Candidate(name="No Contact", source="google_places", place_id="p2")

    assert candidate.website_url is None
    assert candidate.canonical_domain is None
    assert candidate.phone is None
    assert candidate.phone_e164 is None
    assert candidate.address is None
    assert candidate.lat is None
    assert candidate.lng is None
    assert candidate.has_dedup_key is True
    assert candidate.external_ref is None
    assert candidate.dedup_keys() == ("place:p2",)


def test_candidate_without_any_dedup_key_is_flagged() -> None:
    candidate = Candidate(name="Orphan", source="google_places")

    assert candidate.has_dedup_key is False
    assert candidate.dedup_keys() == ()


def test_candidate_dedup_keys_include_domain_and_phone() -> None:
    candidate = Candidate(
        name="Acme",
        source="google_places",
        website_url="https://www.acme.ae",
        phone="+971501234567",
    )

    assert candidate.dedup_keys() == (
        "domain:acme.ae",
        "phone:+971501234567",
    )


def test_candidate_rejects_empty_name() -> None:
    with pytest.raises(ValidationError):
        Candidate(name="   ", source="google_places")


def test_candidate_drops_invalid_website_and_maps_urls() -> None:
    candidate = Candidate(
        name="Bad Links",
        source="google_places",
        website_url="javascript:alert(1)",
        maps_url="mailto:test@example.com",
    )

    assert candidate.website_url is None
    assert candidate.maps_url is None
    assert candidate.canonical_domain is None


def test_clean_http_url() -> None:
    assert clean_http_url(" https://example.com/a ") == "https://example.com/a"
    assert clean_http_url("ftp://example.com") is None
    assert clean_http_url("example.com") is None
    assert clean_http_url(None) is None


def test_phone_normalization_helpers() -> None:
    assert normalize_phone_digits("tel:+971 50 123 4567") == "+971501234567"
    assert normalize_phone_digits("0044 20 1234 5678") == "+442012345678"
    assert normalize_phone_digits("+1 (555) 010-9999 ext 22") == "+15550109999"
    assert normalize_phone_digits("050 123 4567") == "0501234567"
    assert normalize_phone_digits("not a phone") is None

    assert normalize_e164("+971 50 123 4567") == "+971501234567"
    assert normalize_e164("0044 20 1234 5678") == "+442012345678"
    assert normalize_e164("050 123 4567") is None
    assert normalize_e164("+12") is None

    assert normalize_e164("+1234567") == "+1234567"
    assert normalize_e164("+123456789012345") == "+123456789012345"
    assert normalize_e164("+123456") is None
    assert normalize_e164("+1234567890123456") is None
    assert normalize_e164("+012345678") is None
    assert normalize_e164("000123456789") is None


def test_candidate_rejects_invalid_explicit_e164() -> None:
    with pytest.raises(ValidationError):
        Candidate(name="Invalid Phone", source="google_places", phone_e164="+012345678")

    candidate = Candidate(
        name="Derived Invalid Phone",
        source="google_places",
        phone="+012345678",
    )
    assert candidate.phone_e164 is None


def test_candidate_normalizes_country_and_niche_codes() -> None:
    candidate = Candidate(
        name="Acme",
        source="google_places",
        country="ae",
        niche="real_estate",
    )

    assert candidate.country == "AE"
    assert candidate.niche == "REAL_ESTATE"

    with pytest.raises(ValidationError):
        Candidate(name="Acme", source="google_places", country="A1")

    with pytest.raises(ValidationError):
        Candidate(name="Acme", source="google_places", country="AE")

    with pytest.raises(ValidationError):
        Candidate(name="Acme", source="google_places", niche="CLINICS")


def test_normalize_whitespace() -> None:
    assert normalize_whitespace("  a \n b\tc ") == "a b c"
    assert normalize_whitespace("   ") is None
    assert normalize_whitespace(None) is None


def test_discovery_query_defaults() -> None:
    query = DiscoveryQuery(text_query="real estate in Dubai", country="AE", niche="REAL_ESTATE")

    assert query.page_size == 20
    assert query.max_results == 60
    assert query.language == "en"
    assert query.page_token is None


def test_discovery_query_validates_bounds_and_coordinates() -> None:
    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="   ")

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", page_size=21)

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", max_results=61)

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", latitude=25.0)

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", longitude=55.0)


def test_discovery_query_requires_country_and_niche_together() -> None:
    query = DiscoveryQuery(
        text_query="clinics in Dubai",
        country="ae",
        niche="clinics",
    )

    assert query.country == "AE"
    assert query.niche == "CLINICS"

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", country="AE")

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", niche="CLINICS")

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", country="A1", niche="CLINICS")

    with pytest.raises(ValidationError):
        DiscoveryQuery(text_query="x", country="AE", niche="not a code")


def test_discovery_stats_defaults_to_zero() -> None:
    stats = DiscoveryStats()

    assert stats.queries_executed == 0
    assert stats.provider_calls == 0
    assert stats.stored == 0
