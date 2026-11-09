"""Cached access to admin-managed chatbot signatures."""

from time import monotonic

from .repository import load_chatbot_signatures
from .schemas import VendorMatch

_cache: tuple[float, list[VendorMatch]] | None = None
_CACHE_SECONDS = 300


async def get_chatbot_signatures() -> list[VendorMatch]:
    global _cache
    if _cache is not None and monotonic() - _cache[0] < _CACHE_SECONDS:
        return _cache[1]
    signatures = await load_chatbot_signatures()
    _cache = (monotonic(), signatures)
    return signatures


def invalidate_signature_cache() -> None:
    global _cache
    _cache = None
