"""Rule 3: classify WhatsApp handling from observable page signals."""

from collections.abc import Iterable


AUTOMATION_MARKERS = (
    "whatsapp chatbot",
    "whatsapp bot",
    "wati",
    "wati.io",
    "respond.io",
    "interakt",
    "twilio",
    "360dialog",
)


def classify_whatsapp_type(
    page_text: str,
    script_sources: Iterable[str] = (),
    automation_vendor: str | None = None,
) -> dict[str, object]:
    haystack = f"{page_text} {' '.join(script_sources)}".lower()
    if automation_vendor or any(marker in haystack for marker in AUTOMATION_MARKERS):
        return {
            "wa_type": "AUTOMATED",
            "wa_type_confidence": 0.9 if automation_vendor else 0.75,
            "wa_automation_vendor": automation_vendor,
        }
    if "wa.me/" in haystack or "api.whatsapp.com/send" in haystack:
        return {"wa_type": "MANUAL", "wa_type_confidence": 0.8}
    return {"wa_type": "UNKNOWN", "wa_type_confidence": None}
