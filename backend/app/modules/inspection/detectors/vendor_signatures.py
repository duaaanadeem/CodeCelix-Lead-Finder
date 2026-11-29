"""Match admin-configured vendor signatures against inspected page evidence."""

import re
from collections.abc import Iterable

from app.modules.inspection.schemas import VendorMatch


def match_vendor_signatures(
    html: str,
    script_sources: Iterable[str],
    vendors: Iterable[VendorMatch],
    *,
    chatbot: bool,
) -> list[VendorMatch]:
    sources = list(script_sources)
    html_lower = html.lower()
    matches: list[VendorMatch] = []
    required_flag = "is_website_chatbot" if chatbot else "is_whatsapp_automation"

    for vendor in vendors:
        if not getattr(vendor, required_flag):
            continue
        matched = [
            signature
            for signature in vendor.matched_signatures
            if _signature_matches(signature, html, html_lower, sources)
        ]
        if matched:
            matches.append(
                vendor.model_copy(update={"matched_signatures": matched})
            )
    return matches


def _signature_matches(
    signature: str,
    html: str,
    html_lower: str,
    script_sources: list[str],
) -> bool:
    match_type, separator, pattern = signature.partition(":")
    if not separator or not pattern:
        return False
    pattern_lower = pattern.lower()

    if match_type == "SCRIPT_SRC":
        return any(pattern_lower in source.lower() for source in script_sources)
    if match_type == "NETWORK_HOST":
        return pattern_lower in html_lower or any(
            pattern_lower in source.lower() for source in script_sources
        )
    if match_type == "DOM_ID":
        return re.search(
            rf"""id\s*=\s*['"]{re.escape(pattern)}['"]""", html, re.IGNORECASE
        ) is not None
    if match_type == "DOM_CLASS":
        return re.search(
            rf"""class\s*=\s*['"][^'"]*\b{re.escape(pattern)}\b[^'"]*['"]""",
            html,
            re.IGNORECASE,
        ) is not None
    if match_type == "JS_GLOBAL":
        return re.search(rf"\b{re.escape(pattern)}\b", html) is not None
    if match_type == "TEXT_PATTERN":
        return pattern_lower in html_lower
    return False
