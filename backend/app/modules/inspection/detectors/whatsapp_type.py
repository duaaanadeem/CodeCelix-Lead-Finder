"""Rule 3: classify WhatsApp handling from observable page signals."""

from collections.abc import Iterable

from app.modules.inspection.schemas import VendorMatch

from .vendor_signatures import match_vendor_signatures

AUTOMATION_MARKERS = (
    "whatsapp chatbot",
    "whatsapp bot",
    "wati",
    "wati.io",
    "respond.io",
    "interakt",
    "aisensy",
    "twilio",
    "360dialog",
    "manychat",
    "chatfuel",
    "sleekflow",
    "zoko",
    "trengo",
    "gupshup",
    "landbot",
    "kommunicate",
)


def classify_whatsapp_type(
    page_text: str,
    script_sources: Iterable[str] = (),
    automation_vendor: str | None = None,
    vendor_matches: Iterable[VendorMatch] = (),
) -> dict[str, object]:
    sources = list(script_sources)
    haystack = f"{page_text} {' '.join(sources)}".lower()
    matched_vendors = match_vendor_signatures(
        page_text,
        sources,
        vendor_matches,
        chatbot=False,
    )
    if matched_vendors and automation_vendor is None:
        automation_vendor = matched_vendors[0].vendor
    if automation_vendor or any(marker in haystack for marker in AUTOMATION_MARKERS):
        return {
            "wa_type": "AUTOMATED",
            "wa_type_confidence": 0.9 if automation_vendor else 0.75,
            "wa_automation_vendor": automation_vendor,
        }
    if "wa.me/" in haystack or "api.whatsapp.com/send" in haystack:
        return {"wa_type": "MANUAL", "wa_type_confidence": 0.8}
    return {"wa_type": "UNKNOWN", "wa_type_confidence": None}
