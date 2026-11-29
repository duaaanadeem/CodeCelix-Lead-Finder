from unittest.mock import AsyncMock

import pytest

from app.modules.inspection import service
from app.modules.inspection.schemas import InspectionRequest
from app.modules.inspection.tier2_browser import BrowserInspectionPage
from app.modules.inspection.tier1_http import HttpInspectionPage, HttpInspectionSite


@pytest.mark.asyncio
async def test_inspection_uses_tier_two_and_persists_both_screenshots(monkeypatch):
    request = InspectionRequest(
        job_id="11111111-1111-1111-1111-111111111111",
        business_id="22222222-2222-2222-2222-222222222222",
        name="Example Business",
        website_url="https://example.com",
        source="google_places",
    )
    homepage = HttpInspectionPage(
        url="https://example.com",
        status_code=200,
        html="<html><body>Business</body></html>",
        script_sources=[],
        links=["/contact"],
    )
    contact = HttpInspectionPage(
        url="https://example.com/contact",
        status_code=200,
        html="<html><body>Contact</body></html>",
        script_sources=[],
        links=[],
    )
    site = HttpInspectionSite(homepage=homepage, pages=[homepage, contact])
    browser_page = BrowserInspectionPage(
        url="https://example.com",
        html="<html><body>Desktop</body></html>",
        screenshot=b"desktop",
        mobile_html="<html><body>Mobile</body></html>",
        mobile_screenshot=b"mobile",
    )
    upload = AsyncMock(side_effect=["desktop-uri", "mobile-uri", "html-uri"])
    monkeypatch.setattr(service, "get_fresh_inspection", AsyncMock(return_value=None))
    monkeypatch.setattr(service, "get_limit", AsyncMock(return_value=5))
    monkeypatch.setattr(service, "fetch_site", AsyncMock(return_value=site))
    monkeypatch.setattr(service, "render_page", AsyncMock(return_value=browser_page))
    monkeypatch.setattr(service, "save_screenshot", upload)
    monkeypatch.setattr(service, "save_html_snapshot", upload)
    monkeypatch.setattr(service, "get_chatbot_signatures", AsyncMock(return_value=[]))
    monkeypatch.setattr(service, "insert_inspection", AsyncMock(return_value="inspection-id"))
    monkeypatch.setattr(service, "publish_event", AsyncMock())

    result, inspection_id = await service.inspect_business(request)

    assert inspection_id == "inspection-id"
    assert result.tier == 2
    assert result.pages_checked == 2
    assert result.evidence_uri == "desktop-uri"
    assert result.signals.website["mobile_evidence_uri"] == "mobile-uri"
    assert upload.await_count == 3
    service.insert_inspection.assert_awaited_once_with(result, request.job_id)


@pytest.mark.asyncio
async def test_cached_inspection_is_linked_and_event_published(monkeypatch):
    request = InspectionRequest(
        job_id="11111111-1111-1111-1111-111111111111",
        business_id="22222222-2222-2222-2222-222222222222",
        name="Example Business",
        website_url="https://example.com",
        source="google_places",
    )
    cached = {
        "id": "33333333-3333-3333-3333-333333333333",
        "business_id": request.business_id,
        "inspector_version": "1.0",
        "tier": 1,
        "status": "OK",
        "status_detail": None,
        "has_website": True,
        "final_url": "https://example.com",
        "http_status": 200,
        "pages_checked": 1,
        "wa_number_e164": None,
        "wa_status": None,
        "wa_rule": None,
        "wa_type": "UNKNOWN",
        "wa_type_confidence": None,
        "wa_source_url": None,
        "wa_automation_vendor": None,
        "chatbot_value": "NO",
        "chatbot_vendor": None,
        "chatbot_kind": None,
        "phone_public": None,
        "email_public": None,
        "confidence": None,
        "signals": {},
        "evidence_uri": None,
        "html_snapshot_uri": None,
        "duration_ms": 5,
    }
    link_cached = AsyncMock()
    publish = AsyncMock()
    monkeypatch.setattr(service, "get_fresh_inspection", AsyncMock(return_value=cached))
    monkeypatch.setattr(service, "link_existing_inspection", link_cached)
    monkeypatch.setattr(service, "publish_event", publish)

    result, inspection_id = await service.inspect_business(request)

    assert result.business_id == request.business_id
    assert inspection_id == cached["id"]
    link_cached.assert_awaited_once_with(
        request.job_id, request.business_id, cached["id"], "OK"
    )
    publish.assert_awaited_once()


@pytest.mark.asyncio
async def test_cached_inspection_handles_uuid_and_json_string_signals(monkeypatch):
    from uuid import UUID

    request = InspectionRequest(
        job_id="11111111-1111-1111-1111-111111111111",
        business_id="22222222-2222-2222-2222-222222222222",
        name="Example Business",
        website_url="https://example.com",
        source="google_places",
    )
    cached = {
        "id": "33333333-3333-3333-3333-333333333333",
        "business_id": UUID(request.business_id),
        "inspector_version": "1.0",
        "tier": 1,
        "status": "OK",
        "status_detail": None,
        "has_website": True,
        "final_url": "https://example.com",
        "http_status": 200,
        "pages_checked": 1,
        "wa_number_e164": None,
        "wa_status": None,
        "wa_rule": None,
        "wa_type": "UNKNOWN",
        "wa_type_confidence": None,
        "wa_source_url": None,
        "wa_automation_vendor": None,
        "chatbot_value": "NO",
        "chatbot_vendor": None,
        "chatbot_kind": None,
        "phone_public": None,
        "email_public": None,
        "confidence": None,
        "signals": '{"website": {"has_website": true}}',
        "evidence_uri": None,
        "html_snapshot_uri": None,
        "duration_ms": 5,
    }
    monkeypatch.setattr(service, "get_fresh_inspection", AsyncMock(return_value=cached))
    monkeypatch.setattr(service, "link_existing_inspection", AsyncMock())
    monkeypatch.setattr(service, "publish_event", AsyncMock())

    result, inspection_id = await service.inspect_business(request)

    assert result.business_id == request.business_id
    assert result.signals.website["has_website"] is True
    assert inspection_id == cached["id"]


@pytest.mark.asyncio
async def test_robots_allowed_follows_redirect(monkeypatch):
    import httpx
    from app.modules.inspection import safety

    safety._robots_cache.clear()
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        if str(request.url) == "https://example.com/robots.txt":
            return httpx.Response(301, headers={"location": "https://www.example.com/robots.txt"})
        return httpx.Response(200, text="User-agent: *\nAllow: /\n")

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    class DummySemaphore:
        def release(self):
            pass

    monkeypatch.setattr(safety, "validate_url", lambda _url: None)
    monkeypatch.setattr(safety, "acquire_domain_slot", AsyncMock(return_value=DummySemaphore()))
    monkeypatch.setattr(
        safety.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(transport=transport, **{k: v for k, v in kwargs.items() if k != "transport"}),
    )

    allowed = await safety.robots_allowed("https://example.com/contact")

    assert allowed is True
    assert seen_urls == [
        "https://example.com/robots.txt",
        "https://www.example.com/robots.txt",
    ]


@pytest.mark.asyncio
async def test_fetch_page_handles_gzip_without_double_decoding(monkeypatch):
    import gzip
    import httpx
    from app.modules.inspection import tier1_http

    raw_html = b"<html><body>Hello WhatsApp</body></html>"
    compressed = gzip.compress(raw_html)

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={
                "Content-Encoding": "gzip",
                "Content-Type": "text/html; charset=utf-8",
            },
            stream=httpx.ByteStream(compressed),
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    class DummySemaphore:
        def release(self):
            pass

    monkeypatch.setattr(tier1_http, "validate_url", lambda _url: None)
    monkeypatch.setattr(tier1_http, "robots_allowed", AsyncMock(return_value=True))
    monkeypatch.setattr(
        tier1_http, "acquire_domain_slot", AsyncMock(return_value=DummySemaphore())
    )
    monkeypatch.setattr(
        tier1_http.httpx,
        "AsyncClient",
        lambda **kwargs: real_client(
            transport=transport,
            **{k: v for k, v in kwargs.items() if k != "transport"},
        ),
    )

    page = await tier1_http.fetch_page("https://example.com")

    assert page.status_code == 200
    assert "Hello WhatsApp" in page.html


@pytest.mark.asyncio
async def test_on_inspection_requested_persists_non_retryable_errors(monkeypatch):
    import httpx
    from app.modules.inspection import handlers
    from app.modules.inspection.schemas import InspectionResult

    payload = {
        "job_id": "11111111-1111-1111-1111-111111111111",
        "business_id": "22222222-2222-2222-2222-222222222222",
        "name": "Example Business",
        "website_url": "https://example.com",
        "source": "osm",
    }
    failed_result = InspectionResult(
        business_id=payload["business_id"],
        inspector_version="1.0",
        status="ERROR",
        status_detail="inspection error: corrupt",
        has_website=True,
        chatbot_value="UNKNOWN",
    )
    persist_failed = AsyncMock(return_value=(failed_result, "insp-err-1"))

    monkeypatch.setattr(handlers, "is_job_running", AsyncMock(return_value=True))
    monkeypatch.setattr(handlers, "mark_candidate_inspecting", AsyncMock())
    monkeypatch.setattr(
        handlers,
        "inspect_business",
        AsyncMock(side_effect=httpx.DecodingError("corrupt")),
    )
    monkeypatch.setattr(handlers, "persist_failed_inspection", persist_failed)

    output = await handlers.on_inspection_requested({}, payload)

    persist_failed.assert_awaited_once()
    assert persist_failed.call_args[0][2] == "ERROR"
    assert output["inspection_id"] == "insp-err-1"
