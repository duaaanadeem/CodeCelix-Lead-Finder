"""Rule 4: detect website chat widgets with a tri-state result."""

from collections.abc import Iterable

from app.modules.inspection.schemas import VendorMatch


GENERIC_MARKERS = ("chat-widget", "livechat", "chatwoot", "intercom", "crisp", "tawk.to")


def detect_chatbot(
    page_text: str,
    script_sources: Iterable[str] = (),
    vendor_matches: Iterable[VendorMatch] = (),
) -> dict[str, object]:
    matches = list(vendor_matches)
    if matches:
        match = matches[0]
        return {
            "chatbot_value": "YES",
            "chatbot_vendor": match.vendor,
            "chatbot_kind": match.kind or "UNKNOWN_WIDGET",
            "matched_signatures": match.matched_signatures,
        }
    sources = list(script_sources)
    haystack = f"{page_text} {' '.join(sources)}".lower()
    if any(marker in haystack for marker in GENERIC_MARKERS):
        return {
            "chatbot_value": "YES",
            "chatbot_vendor": None,
            "chatbot_kind": "UNKNOWN_WIDGET",
            "matched_signatures": [],
        }
    if page_text or sources:
        return {"chatbot_value": "NO", "matched_signatures": []}
    return {"chatbot_value": "UNKNOWN", "matched_signatures": []}
