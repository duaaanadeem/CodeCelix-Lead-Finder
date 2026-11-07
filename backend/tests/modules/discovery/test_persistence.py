"""Tests for Place-ID-safe persistence preparation. OWNER: Huzaifa."""

from __future__ import annotations

from app.modules.discovery.persistence import prepare_business_persistence
from app.modules.discovery.schemas import Candidate


def test_google_candidate_exposes_only_place_id_as_permanent_identity() -> None:
    plan = prepare_business_persistence(
        Candidate(
            name="Acme Clinic",
            source="Google_Places",
            place_id=" places/abc ",
            website_url="https://acme.ae",
            phone="+971 50 123 4567",
            country="AE",
            city="Dubai",
            city_geoname_id=292223,
            niche="CLINICS",
        )
    )

    assert plan.can_persist is False
    assert plan.place_id == "places/abc"
    assert plan.source == "google_places"
    assert "google_places_terms_allow_permanent_place_id_only" in plan.blockers
    assert "businesses_requires_name_country_niche" in plan.blockers
    assert "inspection_business_handoff_contract_pending" in plan.blockers
    assert "place_id" not in plan.transient_fields
    assert "name" in plan.transient_fields
    assert "website_url" in plan.transient_fields


def test_google_candidate_without_place_id_reports_blocker() -> None:
    plan = prepare_business_persistence(
        Candidate(name="Acme", source="google_places")
    )

    assert plan.place_id is None
    assert "candidate_has_no_google_place_id" in plan.blockers


def test_non_google_source_is_still_blocked_until_contract_exists() -> None:
    plan = prepare_business_persistence(
        Candidate(name="Acme", source="companies_house", external_ref="123")
    )

    assert plan.can_persist is False
    assert plan.transient_fields == ()
    assert "inspection_business_handoff_contract_pending" in plan.blockers
