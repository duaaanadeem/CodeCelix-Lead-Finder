"""Normalization helpers used by discovery candidates.

These helpers are intentionally conservative and dependency-free so that they can be
unit-tested without the shared ``app.core`` utilities.

Coordination note
-----------------
``app.core.phone`` (OWNER: Ali) is expected to provide the authoritative
``normalize_e164(number, country_hint)`` implementation. Until that exists, this
module only derives an E.164 value when the provider supplied an explicitly
international number (a leading ``+`` or ``00``). Local/national numbers are kept
as digits and are not assigned a guessed country code.

Storage of Google Places content is still an open policy decision. These helpers
normalize values in memory only; they do not imply permission to persist them.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_EXTENSION_RE = re.compile(r"(?:ext\.?|extension|x)\s*\d+\s*$", re.IGNORECASE)
_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")


def normalize_whitespace(value: str | None) -> str | None:
    """Collapse runs of whitespace and strip the result."""

    if value is None:
        return None
    normalized = " ".join(str(value).split())
    return normalized or None


def clean_http_url(value: str | None) -> str | None:
    """Return a trimmed http(s) URL, or ``None`` for anything unusable."""

    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    try:
        parsed = urlsplit(text)
    except ValueError:
        return None

    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None

    return text


def normalize_domain(value: str | None) -> str | None:
    """Extract a canonical, lowercase domain from a URL or bare domain.

    - Lowercases the host.
    - Removes a leading ``www.`` and any trailing dot.
    - Drops scheme, path, query, fragment, userinfo, and port.
    - Converts internationalized hostnames to their ASCII (punycode) form.
    """

    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    if not _SCHEME_RE.match(text):
        text = f"//{text}"

    try:
        parsed = urlsplit(text)
    except ValueError:
        return None

    host = parsed.hostname
    if not host:
        return None

    host = host.strip().lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]

    if not host or "." not in host or any(char.isspace() for char in host):
        return None

    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None

    return host or None


def normalize_phone_digits(value: str | None) -> str | None:
    """Return phone digits, preserving an explicit international ``+`` prefix.

    Extensions are removed. A leading ``00`` is converted to ``+``. National
    numbers are returned as digits without a guessed country code.
    """

    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    if text.lower().startswith("tel:"):
        text = text[4:].strip()

    text = _EXTENSION_RE.sub("", text).strip()

    has_plus = text.startswith("+")
    has_leading_zero_zero = text.startswith("00")
    digits = re.sub(r"\D", "", text)

    if not digits:
        return None

    if has_plus:
        return f"+{digits}"

    if has_leading_zero_zero:
        if len(digits) <= 2:
            return None
        return f"+{digits[2:]}"

    return digits


def normalize_e164(value: str | None) -> str | None:
    """Return an E.164 number only when the input is explicitly international."""

    normalized = normalize_phone_digits(value)
    if not normalized or not normalized.startswith("+"):
        return None

    digits = normalized[1:]
    if not 8 <= len(digits) <= 15:
        return None

    return f"+{digits}"
