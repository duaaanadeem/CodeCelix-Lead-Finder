"""Coordinator for website inspection, persistence, and event publication."""

from time import monotonic
import re

import httpx

from app.core.events import BusinessInspectedEvent, publish_event

from .detectors.chatbot import detect_chatbot
from .detectors.website import inspect_website
from .detectors.whatsapp_extract import extract_whatsapp
from .detectors.whatsapp_type import classify_whatsapp_type
from .evidence import save_html_snapshot, save_screenshot
from .repository import (
    get_fresh_inspection,
    insert_inspection,
    link_existing_inspection,
)
from .signatures import get_chatbot_signatures
from .schemas import DetectedSignals, InspectionRequest, InspectionResult
from .tier1_http import fetch_page
from .tier2_browser import render_page


INSPECTOR_VERSION = "1.0"


async def inspect_business(request: InspectionRequest) -> tuple[InspectionResult, str]:
    cached = await get_fresh_inspection(request.business_id)
    if cached:
        cached_values = dict(cached)
        inspection_id = str(cached_values.pop("id", ""))
        await link_existing_inspection(
           request.job_id, request.business_id, inspection_id
          )
        cached_values["signals"] = DetectedSignals.model_validate(
            cached_values.get("signals") or {}
        )
        result = InspectionResult.model_validate(cached_values)
        await _publish_inspection_event(request, result, inspection_id)
        return result, inspection_id

    started = monotonic()
    if request.website_url is None:
        result = InspectionResult(
            business_id=request.business_id,
            inspector_version=INSPECTOR_VERSION,
            status="NO_WEBSITE",
            status_detail="missing_url",
            has_website=False,
            chatbot_value="UNKNOWN",
            signals=DetectedSignals(website={"reason": "missing_url"}),
        )
    else:
        try:
            page = await fetch_page(str(request.website_url))
            inspected_url = page.url
            inspected_html = page.html
            screenshot_uri = None
            tier = 1
            try:
                browser_page = await render_page(page.url)
                inspected_url = browser_page.url
                inspected_html = (
                    f"{browser_page.html}\n{browser_page.mobile_html}"
                )
                screenshot_uri = await save_screenshot(browser_page.screenshot)
                tier = 2
            except RuntimeError:
                pass

            script_sources = re.findall(
                r'<script[^>]+src=["\']([^"\']+)',
                inspected_html,
                re.IGNORECASE,
            )
            website = inspect_website(inspected_url, inspected_html)
            whatsapp = extract_whatsapp(inspected_html, inspected_url)
            wa_type = classify_whatsapp_type(inspected_html, script_sources)
            chatbot = (
                detect_chatbot(
                    inspected_html, script_sources, await get_chatbot_signatures()
                )
                if website["has_website"]
                else {"chatbot_value": "UNKNOWN", "matched_signatures": []}
            )
            result = InspectionResult(
                business_id=request.business_id,
                inspector_version=INSPECTOR_VERSION,
                tier=tier,
                status="OK" if website["has_website"] else "NO_WEBSITE",
                status_detail=str(website["reason"]),
                has_website=bool(website["has_website"]),
                final_url=inspected_url,
                http_status=page.status_code,
                pages_checked=1,
                wa_number_e164=whatsapp.get("wa_number_e164"),
                wa_status=whatsapp.get("wa_status"),
                wa_rule=whatsapp.get("wa_rule"),
                wa_source_url=whatsapp.get("wa_source_url"),
                wa_type=wa_type["wa_type"],
                wa_type_confidence=wa_type["wa_type_confidence"],
                wa_automation_vendor=wa_type.get("wa_automation_vendor"),
                chatbot_value=chatbot["chatbot_value"],
                chatbot_vendor=chatbot.get("chatbot_vendor"),
                chatbot_kind=chatbot.get("chatbot_kind"),
                signals=DetectedSignals(
                    website=website, whatsapp=whatsapp, chatbot=chatbot
                ),
                evidence_uri=screenshot_uri,
                html_snapshot_uri=await save_html_snapshot(inspected_html),
            )
        except httpx.TimeoutException:
            raise
        except (httpx.NetworkError, OSError):
            raise
        except ValueError as exc:
            result = _failed_result(request, "ERROR", str(exc))
    result.duration_ms = round((monotonic() - started) * 1000)
    inspection_id = await insert_inspection(result, request.job_id)
    await _publish_inspection_event(request, result, inspection_id)
    return result, inspection_id


async def persist_failed_inspection(
    request: InspectionRequest,
    detail: str,
    status: str = "ERROR",
) -> tuple[InspectionResult, str]:
    """Persist and publish a terminal failure so it can be reconciled later."""
    result = _failed_result(request, status, detail)
    inspection_id = await insert_inspection(result, request.job_id)
    await _publish_inspection_event(request, result, inspection_id)
    return result, inspection_id


async def _publish_inspection_event(
    request: InspectionRequest,
    result: InspectionResult,
    inspection_id: str,
) -> None:
    await publish_event(
        "business.inspected",
        BusinessInspectedEvent(
            job_id=request.job_id,
            business_id=request.business_id,
            inspection_id=inspection_id,
            has_website=result.has_website,
            wa_number_e164=result.wa_number_e164,
            wa_status=result.wa_status,
            wa_type=result.wa_type,
            chatbot_value=result.chatbot_value,
            confidence=result.confidence,
        ).model_dump(mode="json"),
    )


def _failed_result(
    request: InspectionRequest, status: str, detail: str
) -> InspectionResult:
    return InspectionResult(
        business_id=request.business_id,
        inspector_version=INSPECTOR_VERSION,
        status=status,
        status_detail=detail,
        has_website=True,
        chatbot_value="UNKNOWN",
    )
