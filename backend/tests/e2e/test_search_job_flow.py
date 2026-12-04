"""End-to-end search job lifecycle test with mock DiscoveryProvider. OWNER: Duaa Nadeem."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from app.modules.discovery.fanout import (
    CityRecord,
    FanoutSettings,
    GridSettings,
    KeywordRecord,
)
from app.modules.discovery.providers.base import DiscoveryProvider, ProviderMetadata
from app.modules.discovery.schemas import Candidate, DiscoveryQuery, ProviderPage
from app.modules.discovery.service import run_discovery_for_job
from app.modules.inspection import service as inspection_service
from app.modules.inspection.schemas import InspectionRequest
from app.modules.inspection.tier1_http import HttpInspectionPage, HttpInspectionSite
from app.modules.results.export import create_csv, create_xlsx
from app.modules.search.acceptance import evaluate_inspection
from app.workers.orchestrator_worker import finalize_search_job_if_ready


class _MockDubaiDiscoveryProvider(DiscoveryProvider):
    metadata = ProviderMetadata(
        name="mock_provider",
        display_name="Mock Discovery Provider",
        requires_api_key=False,
    )

    def __init__(self, candidates: list[Candidate]) -> None:
        self._candidates = candidates
        self._called = False

    async def search(self, query: DiscoveryQuery) -> ProviderPage:
        del query
        if self._called:
            return ProviderPage(provider="mock_provider", candidates=[], raw_result_count=0)
        self._called = True
        return ProviderPage(
            provider="mock_provider",
            candidates=list(self._candidates),
            raw_result_count=len(self._candidates),
        )


@dataclass
class _FakeState:
    job_id: UUID
    lead_count: int
    filters: dict[str, Any]
    accepted_count: int = 0
    job_status: str = "RUNNING"
    stop_reason: str | None = None
    shortfall: dict[str, Any] | None = None
    discovery_status: str = "COMPLETED"
    businesses: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    candidates: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    inspections: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    leads: list[dict[str, Any]] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)


class _DummyTx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class _StatefulE2EConn:
    """In-memory asyncpg-compatible connection tracking jobs, businesses, inspections, and leads."""

    def __init__(self, state: _FakeState) -> None:
        self.state = state

    def transaction(self) -> _DummyTx:
        return _DummyTx()

    async def fetchrow(self, sql: str, *args):
        q = " ".join(sql.split())
        if "SELECT lead_count, accepted_count, filters, status FROM search_jobs" in q:
            return {
                "lead_count": self.state.lead_count,
                "accepted_count": self.state.accepted_count,
                "filters": dict(self.state.filters),
                "status": self.state.job_status,
            }
        if "SELECT status FROM job_candidates" in q and "FOR UPDATE" in q:
            cand = self.state.candidates.get(args[1])
            return {"status": cand["status"]} if cand else None
        if "FROM inspections WHERE id = $1 AND business_id = $2" in q:
            insp = self.state.inspections.get(args[0])
            return insp if insp and insp["business_id"] == args[1] else None
        if "SELECT status, lead_count, accepted_count, discovery_state FROM search_jobs" in q:
            return {
                "status": self.state.job_status,
                "lead_count": self.state.lead_count,
                "accepted_count": self.state.accepted_count,
                "discovery_state": {"status": self.state.discovery_status},
            }
        if "SELECT lead_count, accepted_count FROM search_jobs" in q:
            return {
                "lead_count": self.state.lead_count,
                "accepted_count": self.state.accepted_count,
            }
        if "UPDATE search_jobs SET status = $2" in q and "RETURNING id" in q:
            self.state.job_status = args[1]
            self.state.stop_reason = args[2]
            self.state.shortfall = json.loads(args[3])
            return {"id": self.state.job_id}
        if "INSERT INTO job_events" in q and "RETURNING id" in q:
            event_id = len(self.state.events) + 1
            self.state.events.append({"id": event_id, "type": args[1], "payload": args[2]})
            return {"id": event_id}
        return None

    async def fetchval(self, sql: str, *args):
        q = " ".join(sql.split())
        if "SELECT EXISTS ( SELECT 1 FROM leads" in q:
            wa_num = args[1]
            return any(lead["wa_number_e164"] == wa_num for lead in self.state.leads)
        if "SELECT COUNT(*) FROM job_candidates" in q:
            unfinished = set(args[1])
            return sum(1 for c in self.state.candidates.values() if c["status"] in unfinished)
        if "INSERT INTO job_events" in q:
            return len(self.state.events) + 1
        return None

    async def fetch(self, sql: str, *args):
        q = " ".join(sql.split())
        if "FROM v_job_shortfall" in q:
            counts: dict[str, int] = {}
            for cand in self.state.candidates.values():
                if cand["reject_reason"]:
                    counts[cand["reject_reason"]] = counts.get(cand["reject_reason"], 0) + 1
            return [
                {"reject_reason": reason, "count": count}
                for reason, count in sorted(counts.items(), key=lambda item: -item[1])
            ]
        return []

    async def execute(self, sql: str, *args):
        q = " ".join(sql.split())
        if "INSERT INTO leads" in q:
            insp = self.state.inspections[args[2]]
            biz = self.state.businesses[args[1]]
            self.state.leads.append(
                {
                    "business_id": args[1],
                    "inspection_id": args[2],
                    "name": biz["name"],
                    "website_url": biz["website_url"],
                    "address": biz["address"],
                    "city": biz["city"],
                    "country": biz["country"],
                    "niche": biz["niche"],
                    "wa_number_e164": insp["wa_number_e164"],
                    "wa_status": insp["wa_status"],
                    "wa_type": insp["wa_type"],
                    "chatbot_value": insp["chatbot_value"],
                    "has_website": insp["has_website"],
                    "confidence": insp["confidence"],
                    "hot_lead": insp["wa_type"] == "MANUAL" and insp["chatbot_value"] == "NO",
                }
            )
            self.state.accepted_count += 1
        elif "UPDATE job_candidates SET status = 'ACCEPTED'" in q:
            cand = self.state.candidates[args[1]]
            cand["status"] = "ACCEPTED"
            cand["inspection_id"] = args[2]
            cand["reject_reason"] = None
        elif "UPDATE job_candidates SET status = $3, reject_reason = $4" in q:
            cand = self.state.candidates[args[1]]
            cand["status"] = args[2]
            cand["reject_reason"] = args[3]
            cand["inspection_id"] = args[4]
        elif "INSERT INTO job_events" in q:
            self.state.events.append({"type": args[1], "payload": args[2]})


def _build_candidates() -> list[Candidate]:
    return [
        Candidate(
            name="Think Realty",
            source="mock_provider",
            external_ref="node/1",
            website_url="https://thinkrealty.ae",
            country="AE",
            city="Dubai",
            city_geoname_id=292223,
            niche="REAL_ESTATE",
        ),
        Candidate(
            name="Desert Holdings",
            source="mock_provider",
            external_ref="node/2",
            website_url=None,
            country="AE",
            city="Dubai",
            city_geoname_id=292223,
            niche="REAL_ESTATE",
        ),
        Candidate(
            name="Marina Realty Group",
            source="mock_provider",
            external_ref="node/3",
            website_url="https://marinarealty.ae",
            country="AE",
            city="Dubai",
            city_geoname_id=292223,
            niche="REAL_ESTATE",
        ),
        Candidate(
            name="BotEstate Dubai",
            source="mock_provider",
            external_ref="node/4",
            website_url="https://botestate.ae",
            country="AE",
            city="Dubai",
            city_geoname_id=292223,
            niche="REAL_ESTATE",
        ),
    ]


async def _run_pipeline_with_target(monkeypatch, target_leads: int) -> tuple[_FakeState, list[dict[str, Any]]]:
    job_id = uuid4()
    state = _FakeState(
        job_id=job_id,
        lead_count=target_leads,
        filters={
            "whatsapp_confirmed_only": True,
            "manual_whatsapp_only": True,
            "no_chatbot_only": True,
            "website_required": True,
        },
    )
    conn = _StatefulE2EConn(state)
    pool = MagicMock()
    acquire = MagicMock()
    acquire.__aenter__ = AsyncMock(return_value=conn)
    acquire.__aexit__ = AsyncMock(return_value=False)
    pool.acquire.return_value = acquire

    candidates = _build_candidates()
    provider = _MockDubaiDiscoveryProvider(candidates)

    async def fake_validate_scope(_conn, country, niche, **_kwargs):
        obj = MagicMock()
        obj.country = country
        obj.niche = niche
        obj.city_ids = [292223]
        return obj

    async def fake_market_inputs(_conn, _city_ids, **_kwargs):
        city = CityRecord(
            geoname_id=292223,
            country="AE",
            name="Dubai",
            lat=25.077,
            lng=55.309,
        )
        market_inputs = MagicMock()
        market_inputs.cities = (city,)
        market_inputs.districts = ()
        market_inputs.missing_city_ids = ()
        return market_inputs

    async def fake_persist_candidate(_conn, candidate: Candidate, **_kwargs):
        biz_id = uuid4()
        state.businesses[biz_id] = candidate.model_dump()
        state.candidates[biz_id] = {
            "status": "QUEUED",
            "inspection_id": None,
            "reject_reason": None,
        }
        outcome = MagicMock()
        outcome.business_id = str(biz_id)
        outcome.can_inspect = True
        outcome.blockers = ()
        return outcome

    html_by_url = {
        "https://thinkrealty.ae": (
            '<html><body><h1>Think Realty Dubai</h1>'
            '<a href="https://wa.me/971524474455">Chat on WhatsApp</a></body></html>'
        ),
        "https://marinarealty.ae": (
            "<html><body><h1>Marina Realty</h1><p>Email: info@marinarealty.ae</p></body></html>"
        ),
        "https://botestate.ae": (
            '<html><head><script src="https://widget.intercom.io/widget/abc123"></script></head>'
            '<body><a href="https://wa.me/971501112233">WhatsApp</a></body></html>'
        ),
    }

    async def fake_fetch_site(url: str, _links=None, max_pages: int = 5):
        del max_pages
        normalized_url = url.rstrip("/")
        page = HttpInspectionPage(
            url=url,
            status_code=200,
            html=html_by_url[normalized_url],
            script_sources=[
                "https://widget.intercom.io/widget/abc123"
            ]
            if "botestate" in url
            else [],
            links=[],
        )
        return HttpInspectionSite(homepage=page, pages=[page])

    async def fake_insert_inspection(result, _job_id: str) -> str:
        insp_id = uuid4()
        biz_uuid = UUID(result.business_id)
        state.inspections[insp_id] = {
            "id": insp_id,
            "business_id": biz_uuid,
            "status": result.status,
            "has_website": result.has_website,
            "wa_number_e164": result.wa_number_e164,
            "wa_status": result.wa_status,
            "wa_type": result.wa_type,
            "chatbot_value": result.chatbot_value,
            "confidence": result.confidence,
        }
        state.candidates[biz_uuid]["status"] = "INSPECTED"
        state.candidates[biz_uuid]["inspection_id"] = insp_id
        return str(insp_id)

    with (
        patch("app.modules.discovery.service.validate_market_scope", side_effect=fake_validate_scope),
        patch("app.modules.discovery.service.load_market_inputs", side_effect=fake_market_inputs),
        patch(
            "app.modules.discovery.repository.load_enabled_keywords",
            AsyncMock(
                return_value=(
                    KeywordRecord(
                        niche="REAL_ESTATE",
                        language="en",
                        keyword="real estate",
                    ),
                )
            ),
        ),
        patch("app.modules.discovery.service.persist_business_candidate", side_effect=fake_persist_candidate),
    ):
        discovery_report = await run_discovery_for_job(
            conn,
            job_id=job_id,
            country="AE",
            niche="REAL_ESTATE",
            city_ids=[292223],
            provider=provider,
            fanout_settings=FanoutSettings(languages=("en",), max_queries=1),
            grid_settings=GridSettings(),
        )

    assert len(discovery_report.inspection_handoffs) == 4

    monkeypatch.setattr(inspection_service, "get_fresh_inspection", AsyncMock(return_value=None))
    monkeypatch.setattr(inspection_service, "get_limit", AsyncMock(return_value=5))
    monkeypatch.setattr(inspection_service, "fetch_site", fake_fetch_site)
    monkeypatch.setattr(
        inspection_service,
        "render_page",
        AsyncMock(side_effect=RuntimeError("Playwright disabled in unit e2e")),
    )
    monkeypatch.setattr(inspection_service, "get_chatbot_signatures", AsyncMock(return_value=[]))
    monkeypatch.setattr(inspection_service, "save_html_snapshot", AsyncMock(return_value="/api/v1/evidence/snap.html"))
    monkeypatch.setattr(inspection_service, "insert_inspection", fake_insert_inspection)
    monkeypatch.setattr(inspection_service, "publish_event", AsyncMock())

    eval_outcomes: list[dict[str, Any]] = []
    for handoff in discovery_report.inspection_handoffs:
        req = InspectionRequest.model_validate(handoff)
        _res, insp_id = await inspection_service.inspect_business(req)
        outcome = await evaluate_inspection(
            conn,
            job_id=job_id,
            business_id=UUID(req.business_id),
            inspection_id=UUID(insp_id),
        )
        eval_outcomes.append(outcome)

    await finalize_search_job_if_ready({"db_pool": pool}, job_id)
    return state, eval_outcomes


@pytest.mark.asyncio
async def test_end_to_end_search_job_flow_partial_and_export(monkeypatch) -> None:
    state, outcomes = await _run_pipeline_with_target(monkeypatch, target_leads=5)

    assert state.job_status == "PARTIAL"
    assert state.stop_reason == "CANDIDATES_EXHAUSTED"
    assert state.accepted_count == 1
    assert len(state.leads) == 1
    assert state.leads[0]["name"] == "Think Realty"
    assert state.leads[0]["wa_number_e164"] == "+971524474455"

    reasons = {o["reason"] for o in outcomes}
    assert reasons == {None, "NO_WEBSITE", "NO_WHATSAPP", "FILTER_HAS_CHATBOT"}
    assert state.shortfall is not None
    assert state.shortfall["breakdown"] == {
        "NO_WEBSITE": 1,
        "NO_WHATSAPP": 1,
        "FILTER_HAS_CHATBOT": 1,
    }

    csv_bytes = create_csv(state.leads)
    xlsx_bytes = create_xlsx(state.leads)
    assert b"Think Realty" in csv_bytes
    assert b"+971524474455" in csv_bytes
    assert xlsx_bytes.startswith(b"PK")


@pytest.mark.asyncio
async def test_end_to_end_search_job_flow_completed_when_target_reached(monkeypatch) -> None:
    state, _outcomes = await _run_pipeline_with_target(monkeypatch, target_leads=1)

    assert state.job_status == "COMPLETED"
    assert state.stop_reason == "TARGET_REACHED"
    assert state.accepted_count == 1
