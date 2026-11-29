"""Rule 2: extract WhatsApp links and phone numbers from page material."""

import re
from urllib.parse import unquote, urlparse


_WA_LINK = re.compile(
    r"(?:https?://)?(?:"
    r"(?:wa\.me|chat\.whatsapp\.com)/[^\s\"'<>]*"
    r"|api\.whatsapp\.com/send(?:\?[^\s\"'<>]*)?"
    r")",
    re.IGNORECASE,
)
_PHONE = re.compile(r"\+?[1-9]\d{6,14}")


def extract_whatsapp(html: str, source_url: str | None = None) -> dict[str, object]:
    """Find the strongest WhatsApp signal without inventing a number."""
    links = [unquote(match.rstrip(".,);")) for match in _WA_LINK.findall(html)]
    probable_link = False
    for link in links:
        candidate = link if link.startswith("http") else f"https://{link}"
        parsed = urlparse(candidate)
        query = parsed.query
        phone_match = re.search(
            r"(?:phone|number)=(\+?\d{7,15})", query, re.I
        )
        assume_international = phone_match is not None
        if phone_match is None:
            phone_match = re.search(r"/(\+?\d{7,15})(?:/|$)", parsed.path)
            assume_international = phone_match is not None
        if phone_match:
            number = _normalize_number(
                phone_match.group(1),
                assume_international=assume_international,
            )
            if number:
                return {
                    "wa_number_e164": number,
                    "wa_status": "CONFIRMED",
                    "wa_rule": 1,
                    "wa_source_url": source_url,
                    "links": links,
                }
        probable_link = True

    for match in _PHONE.finditer(html):
        number = _normalize_number(match.group(0))
        if number and "whatsapp" in html[max(0, match.start() - 80): match.end() + 80].lower():
            return {
                "wa_number_e164": number,
                "wa_status": "PROBABLE",
                "wa_rule": 3,
                "wa_source_url": source_url,
                "links": [],
            }
    if probable_link:
        return {
            "wa_status": None,
            "wa_rule": 1,
            "wa_source_url": source_url,
            "links": links,
        }
    return {"wa_status": None, "wa_rule": None, "wa_source_url": None, "links": []}


def _normalize_number(
    value: str, *, assume_international: bool = False
) -> str | None:
    digits = re.sub(r"\D", "", value)
    if (value.startswith("+") or assume_international) and 7 <= len(digits) <= 15:
        return f"+{digits}"
    return None
