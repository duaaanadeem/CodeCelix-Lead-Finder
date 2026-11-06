"""PUBLIC API for business discovery module. OWNER: Muhammad Huzaifa Yousaf.

Stage A exposes schemas, provider abstraction, the Google Places provider, and
provider-selection/resilience primitives. Database persistence, fan-out,
deduplication, event handlers, and the worker entrypoint are implemented in
later stages.

Exports are resolved lazily so importing pure modules (for example
``discovery.resilience``) does not require optional provider dependencies.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    # Schemas
    "Candidate": (".schemas", "Candidate"),
    "DiscoveryQuery": (".schemas", "DiscoveryQuery"),
    "DiscoveryStats": (".schemas", "DiscoveryStats"),
    "ProviderPage": (".schemas", "ProviderPage"),
    "ProviderResult": (".schemas", "ProviderResult"),
    # Provider abstraction
    "DiscoveryProvider": (".providers.base", "DiscoveryProvider"),
    "ProviderMetadata": (".providers.base", "ProviderMetadata"),
    "ProviderError": (".providers.base", "ProviderError"),
    "ProviderAuthError": (".providers.base", "ProviderAuthError"),
    "ProviderInvalidRequestError": (".providers.base", "ProviderInvalidRequestError"),
    "ProviderResponseError": (".providers.base", "ProviderResponseError"),
    "ProviderRateLimitError": (".providers.base", "ProviderRateLimitError"),
    "ProviderTimeoutError": (".providers.base", "ProviderTimeoutError"),
    "ProviderTransientError": (".providers.base", "ProviderTransientError"),
    # Google Places
    "GooglePlacesConfig": (".providers.google_places", "GooglePlacesConfig"),
    "GooglePlacesProvider": (".providers.google_places", "GooglePlacesProvider"),
    "GooglePlaceRaw": (".providers.google_places", "GooglePlaceRaw"),
    "GoogleTextSearchRaw": (".providers.google_places", "GoogleTextSearchRaw"),
    # Registry
    "ProviderRegistry": (".providers.registry", "ProviderRegistry"),
    "ProviderRegistration": (".providers.registry", "ProviderRegistration"),
    "ProviderRegistrationError": (".providers.registry", "ProviderRegistrationError"),
    "UnknownProviderError": (".providers.registry", "UnknownProviderError"),
    # Resilience
    "CircuitBreaker": (".resilience", "CircuitBreaker"),
    "CircuitOpenError": (".resilience", "CircuitOpenError"),
    "CircuitState": (".resilience", "CircuitState"),
    "RetryPolicy": (".resilience", "RetryPolicy"),
    "retry_async": (".resilience", "retry_async"),
    "with_timeout": (".resilience", "with_timeout"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> Any:
    try:
        module_name, attribute = _EXPORTS[name]
    except KeyError:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from None

    value = getattr(import_module(module_name, __package__), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
