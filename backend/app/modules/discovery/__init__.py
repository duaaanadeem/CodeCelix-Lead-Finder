"""PUBLIC API for business discovery module. OWNER: Muhammad Huzaifa Yousaf.

Stages A and B expose schemas, provider abstraction, the Google Places provider,
provider-selection/resilience primitives, pure fan-out planning, pure
deduplication/suppression matching, policy-gated business persistence, and the
pure inspection handoff builder. Event handlers, worker/job wiring, and search
orchestration remain in later stages.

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
    # OpenStreetMap Overpass
    "OverpassConfig": (".providers.overpass", "OverpassConfig"),
    "OverpassProvider": (".providers.overpass", "OverpassProvider"),
    "OverpassElementRaw": (".providers.overpass", "OverpassElementRaw"),
    "OverpassResponseRaw": (".providers.overpass", "OverpassResponseRaw"),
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
    # Fan-out
    "CityRecord": (".fanout", "CityRecord"),
    "DiscoveryScope": (".fanout", "DiscoveryScope"),
    "DistrictRecord": (".fanout", "DistrictRecord"),
    "FanoutSettings": (".fanout", "FanoutSettings"),
    "GOOGLE_PLACES_MAX_PAGE_SIZE": (".fanout", "GOOGLE_PLACES_MAX_PAGE_SIZE"),
    "GOOGLE_PLACES_RESULT_CEILING": (".fanout", "GOOGLE_PLACES_RESULT_CEILING"),
    "GridSettings": (".fanout", "GridSettings"),
    "GridTileRecord": (".fanout", "GridTileRecord"),
    "KeywordRecord": (".fanout", "KeywordRecord"),
    "PageRequest": (".fanout", "PageRequest"),
    "PlannedQuery": (".fanout", "PlannedQuery"),
    "QueryCursor": (".fanout", "QueryCursor"),
    "SUPPORTED_LANGUAGES": (".fanout", "SUPPORTED_LANGUAGES"),
    "advance_cursor": (".fanout", "advance_cursor"),
    "expand_queries": (".fanout", "expand_queries"),
    "grid_tiles_for_city": (".fanout", "grid_tiles_for_city"),
    "next_page_request": (".fanout", "next_page_request"),
    "start_cursor": (".fanout", "start_cursor"),
    # Market integration
    "MarketInputError": (".market", "MarketInputError"),
    "MarketSnapshot": (".market", "MarketSnapshot"),
    "city_from_market": (".market", "city_from_market"),
    "district_from_market": (".market", "district_from_market"),
    "load_market_inputs": (".market", "load_market_inputs"),
    # Business persistence
    "BusinessPersistenceOutcome": (".persistence", "BusinessPersistenceOutcome"),
    "BusinessPersistencePlan": (".persistence", "BusinessPersistencePlan"),
    "BusinessPersistenceResult": (".persistence", "BusinessPersistenceResult"),
    "BusinessPersistenceStatus": (".persistence", "BusinessPersistenceStatus"),
    "persist_business_candidate": (".persistence", "persist_business_candidate"),
    "persist_candidate": (".persistence", "persist_candidate"),
    "prepare_business_persistence": (".persistence", "prepare_business_persistence"),
    # Inspection handoff
    "InspectionHandoff": (".handoff", "InspectionHandoff"),
    "build_handoff": (".handoff", "build_handoff"),
    "build_inspection_handoff": (".handoff", "build_inspection_handoff"),
    # Service orchestration
    "CandidateAssessment": (".service", "CandidateAssessment"),
    "DiscoveryJobCandidateResult": (".service", "DiscoveryJobCandidateResult"),
    "DiscoveryJobReport": (".service", "DiscoveryJobReport"),
    "DiscoveryQueryError": (".service", "DiscoveryQueryError"),
    "DiscoveryReport": (".service", "DiscoveryReport"),
    "assess_candidate": (".service", "assess_candidate"),
    "assess_candidates": (".service", "assess_candidates"),
    "build_default_registry": (".service", "build_default_registry"),
    "build_google_places_registry": (".service", "build_google_places_registry"),
    "build_overpass_registry": (".service", "build_overpass_registry"),
    "discover": (".service", "discover"),
    "run_discovery": (".service", "run_discovery"),
    "run_discovery_for_job": (".service", "run_discovery_for_job"),
    # Deduplication
    "CandidateLike": (".dedup", "CandidateLike"),
    "DedupResult": (".dedup", "DedupResult"),
    "ExistingBusiness": (".dedup", "ExistingBusiness"),
    "KeyMatch": (".dedup", "KeyMatch"),
    "MatchKind": (".dedup", "MatchKind"),
    "SuppressionEntry": (".dedup", "SuppressionEntry"),
    "SuppressionKind": (".dedup", "SuppressionKind"),
    "SuppressionResult": (".dedup", "SuppressionResult"),
    "match_candidate": (".dedup", "match_candidate"),
    "match_suppression": (".dedup", "match_suppression"),
    "suppression_hash": (".dedup", "suppression_hash"),
    "suppression_key": (".dedup", "suppression_key"),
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
