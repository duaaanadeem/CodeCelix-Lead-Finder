"""Rule 1: determine whether a candidate has a usable business website."""

from urllib.parse import urlparse


SOCIAL_HOSTS = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "linktr.ee",
    "tiktok.com",
    "twitter.com",
    "x.com",
    "youtube.com",
}
PARKED_MARKERS = ("domain parked", "buy this domain", "coming soon", "under construction")


def inspect_website(url: str | None, html: str = "") -> dict[str, object]:
    """Return a deterministic website decision and supporting signals."""
    if not url:
        return {"has_website": False, "reason": "missing_url"}

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if parsed.scheme not in {"http", "https"} or not host:
        return {"has_website": False, "reason": "invalid_url"}
    if any(host == social or host.endswith(f".{social}") for social in SOCIAL_HOSTS):
        return {"has_website": False, "reason": "social_or_link_in_bio"}
    lowered_html = html.lower()
    if any(marker in lowered_html for marker in PARKED_MARKERS):
        return {"has_website": False, "reason": "parked_or_placeholder"}
    return {"has_website": True, "reason": "valid_domain", "domain": host}
