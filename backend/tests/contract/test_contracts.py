"""API contracts and domain event schema validation tests. OWNER: Duaa Nadeem."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest

from app.core.events import (
    BusinessInspectedEvent,
    CandidatesDiscoveredEvent,
    LeadAcceptedEvent,
    SearchJobCreatedEvent,
    SearchJobFinishedEvent,
)
from app.main import app
from scripts.export_openapi import build_openapi_schema

OPENAPI_SPEC_PATH = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"


def test_openapi_schema_matches_committed_spec() -> None:
    assert OPENAPI_SPEC_PATH.is_file(), (
        f"Missing {OPENAPI_SPEC_PATH}; run python scripts/export_openapi.py"
    )
    committed = json.loads(OPENAPI_SPEC_PATH.read_text(encoding="utf-8"))
    live = build_openapi_schema()
    assert committed == live


def test_required_api_routes_are_registered() -> None:
    paths = app.openapi()["paths"]
    expected: dict[str, set[str]] = {
        "/health": {"get"},
        "/v1/auth/register": {"post"},
        "/v1/auth/login": {"post"},
        "/v1/auth/verify-email": {"post"},
        "/v1/auth/resend-verification": {"post"},
        "/v1/auth/me": {"get"},
        "/v1/auth/refresh": {"post"},
        "/v1/auth/logout": {"post"},
        "/v1/auth/forgot-password": {"post"},
        "/v1/auth/reset-password": {"post"},
        "/v1/auth/change-password": {"post"},
        "/v1/markets": {"get"},
        "/v1/markets/{cc}/cities": {"get"},
        "/v1/markets/{cc}/regions": {"get"},
        "/v1/search-jobs": {"get", "post"},
        "/v1/search-jobs/{job_id}": {"get", "delete"},
        "/v1/search-jobs/{job_id}/cancel": {"post"},
        "/v1/search-jobs/{job_id}/resume": {"post"},
        "/v1/search-jobs/{job_id}/activity": {"get"},
        "/v1/search-jobs/{job_id}/events": {"get"},
        "/v1/search-jobs/{job_id}/leads": {"get"},
        "/v1/search-jobs/{job_id}/export": {"get"},
        "/v1/leads/{lead_id}/feedback": {"post"},
    }
    for path, methods in expected.items():
        assert path in paths, f"Missing OpenAPI route: {path}"
        registered_methods = {m.lower() for m in paths[path].keys()}
        assert methods.issubset(registered_methods), (
            f"Route {path} missing methods {methods - registered_methods}"
        )


def test_domain_event_schemas_validate_and_serialize() -> None:
    job_id = str(uuid4())
    business_id = str(uuid4())
    inspection_id = str(uuid4())

    events = [
        SearchJobCreatedEvent(
            job_id=job_id,
            user_id=str(uuid4()),
            country="AE",
            niche="REAL_ESTATE",
            city_ids=[292223],
            lead_count=50,
            filters={"no_chatbot_only": True},
        ),
        CandidatesDiscoveredEvent(
            job_id=job_id,
            business_ids=[business_id],
            count=1,
            source_query="AE|REAL_ESTATE|real estate|city:Dubai",
        ),
        BusinessInspectedEvent(
            job_id=job_id,
            business_id=business_id,
            inspection_id=inspection_id,
            has_website=True,
            wa_number_e164="+971524474455",
            wa_status="CONFIRMED",
            wa_type="MANUAL",
            chatbot_value="NO",
            confidence=0.95,
        ),
        LeadAcceptedEvent(
            job_id=job_id,
            lead_id=str(uuid4()),
            business_id=business_id,
            accepted_count=1,
            target_count=50,
        ),
        SearchJobFinishedEvent(
            job_id=job_id,
            status="PARTIAL",
            accepted_count=1,
            target_count=50,
            shortfall={"requested": 50, "accepted": 1, "missing": 49},
        ),
    ]

    for event in events:
        payload = event.model_dump(mode="json")
        restored = type(event).model_validate(payload)
        assert restored.event_id == event.event_id
        assert restored.job_id == job_id


@pytest.mark.asyncio
async def test_protected_endpoints_reject_unauthenticated_requests(
    api_client: httpx.AsyncClient,
) -> None:
    from app.core.deps import get_db

    async def fake_db():
        yield AsyncMock()

    app.dependency_overrides[get_db] = fake_db
    try:
        with patch("app.main.check_db_health", AsyncMock(return_value=True)):
            health = await api_client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        for path in ("/v1/auth/me", "/v1/search-jobs", "/v1/markets"):
            res = await api_client.get(path)
            assert res.status_code == 401, (
                f"Expected 401 for unauthenticated GET {path}, got {res.status_code}"
            )
    finally:
        app.dependency_overrides.clear()
