"""Tests for the pure inspection handoff contract. OWNER: Huzaifa."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.discovery.handoff import (
    InspectionHandoff,
    build_inspection_handoff,
)
from app.modules.discovery.schemas import Candidate

_JOB_ID = "11111111-1111-1111-1111-111111111111"
_BUSINESS_ID = "22222222-2222-2222-2222-222222222222"


def test_handoff_payload_matches_confirmed_contract() -> None:
    handoff = InspectionHandoff(
        job_id=_JOB_ID,
        business_id=_BUSINESS_ID,
        name="  Acme   Clinic ",
        website_url="https://WWW.Acme.Example/contact",
        phone_e164="+971 50 123 4567",
        country="ae",
        city=" Dubai ",
        niche="salon",
        source="google_places",
        discovered_links=[
            "https://acme.example/about",
            "http://acme.example/contact",
        ],
    )

    assert handoff.to_payload() == {
        "job_id": _JOB_ID,
        "business_id": _BUSINESS_ID,
        "name": "Acme Clinic",
        "website_url": "https://WWW.Acme.Example/contact",
        "phone_e164": "+971501234567",
        "country": "AE",
        "city": "Dubai",
        "niche": "salon",
        "source": "google_places",
        "discovered_links": [
            "https://acme.example/about",
            "http://acme.example/contact",
        ],
    }


def test_handoff_allows_null_optional_fields_and_empty_links() -> None:
    handoff = InspectionHandoff(
        job_id=_JOB_ID,
        business_id=_BUSINESS_ID,
        name="Acme",
        website_url=None,
        phone_e164=None,
        country="PK",
        city="Lahore",
        niche="clinic",
        source="companies_house",
    )

    assert handoff.website_url is None
    assert handoff.phone_e164 is None
    assert handoff.discovered_links == []


@pytest.mark.parametrize("field", ["job_id", "business_id"])
def test_handoff_rejects_invalid_uuid(field: str) -> None:
    values = {
        "job_id": _JOB_ID,
        "business_id": _BUSINESS_ID,
        "name": "Acme",
        "country": "PK",
        "city": "Lahore",
        "niche": "clinic",
        "source": "google_places",
    }
    values[field] = "not-a-uuid"

    with pytest.raises(ValidationError):
        InspectionHandoff(**values)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("website_url", "not-a-url"),
        ("phone_e164", "050 123 4567"),
        ("country", "Pakistan"),
        ("city", ""),
        ("niche", ""),
        ("source", ""),
    ],
)
def test_handoff_rejects_invalid_scalar_fields(field: str, value: str) -> None:
    values = {
        "job_id": _JOB_ID,
        "business_id": _BUSINESS_ID,
        "name": "Acme",
        "country": "PK",
        "city": "Lahore",
        "niche": "clinic",
        "source": "google_places",
    }
    values[field] = value

    with pytest.raises(ValidationError):
        InspectionHandoff(**values)


def test_handoff_rejects_invalid_discovered_link() -> None:
    with pytest.raises(ValidationError):
        InspectionHandoff(
            job_id=_JOB_ID,
            business_id=_BUSINESS_ID,
            name="Acme",
            country="PK",
            city="Lahore",
            niche="clinic",
            source="google_places",
            discovered_links=["https://acme.example", "javascript:alert(1)"],
        )


def test_handoff_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        InspectionHandoff(
            job_id=_JOB_ID,
            business_id=_BUSINESS_ID,
            name="Acme",
            country="PK",
            city="Lahore",
            niche="clinic",
            source="google_places",
            place_id="places/abc",
        )


def test_build_handoff_uses_only_caller_supplied_ids() -> None:
    candidate = Candidate(
        name="Acme Clinic",
        source="google_places",
        place_id="places/abc",
        external_ref="places/abc",
        website_url="https://acme.example",
        phone="+971 50 123 4567",
        country="AE",
        city="Dubai",
        niche="CLINICS",
    )

    handoff = build_inspection_handoff(
        candidate,
        job_id=_JOB_ID,
        business_id=_BUSINESS_ID,
        discovered_links=("https://acme.example/about",),
    )

    assert str(handoff.job_id) == _JOB_ID
    assert str(handoff.business_id) == _BUSINESS_ID
    assert handoff.name == "Acme Clinic"
    assert handoff.website_url == "https://acme.example"
    assert handoff.phone_e164 == "+971501234567"
    assert handoff.country == "AE"
    assert handoff.city == "Dubai"
    assert handoff.niche == "CLINICS"
    assert handoff.source == "google_places"
    assert handoff.discovered_links == ["https://acme.example/about"]


def test_build_handoff_requires_city() -> None:
    candidate = Candidate(
        name="Acme",
        source="google_places",
        country="AE",
        city=None,
        niche="CLINICS",
    )

    with pytest.raises(ValidationError):
        build_inspection_handoff(
            candidate,
            job_id=_JOB_ID,
            business_id=_BUSINESS_ID,
        )


@pytest.mark.parametrize("missing", ["country", "city", "niche"])
def test_handoff_schema_requires_confirmed_scope_fields(missing: str) -> None:
    values = {
        "job_id": _JOB_ID,
        "business_id": _BUSINESS_ID,
        "name": "Acme",
        "country": "AE",
        "city": "Dubai",
        "niche": "CLINICS",
        "source": "google_places",
    }
    values[missing] = None

    with pytest.raises(ValidationError):
        InspectionHandoff(**values)
