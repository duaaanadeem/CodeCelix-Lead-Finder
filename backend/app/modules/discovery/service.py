"""Discovery batch service: market input -> provider candidates -> assessments.

The service orchestrates the contract-independent discovery pipeline:

1. validate the country/niche/city scope through Market,
2. load enabled keyword packs and Market city/district records,
3. expand deterministic provider queries (with optional no-district grid),
4. run every selected provider through the provider interface,
5. deduplicate in-run provider results and assess suppression/DB dedup.

It deliberately performs no business writes, event publishing, worker/job
association, or cursor persistence. Those contracts remain pending.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.modules.market import validate_scope as validate_market_scope

from . import repository
from .dedup import (
    DedupResult,
    MatchKind,
    SuppressionResult,
    match_candidate,
    match_suppression,
)
from .fanout import (
    DiscoveryScope,
    FanoutSettings,
    GridSettings,
    PlannedQuery,
    advance_cursor,
    expand_queries,
    next_page_request,
    start_cursor,
)
from .market import load_market_inputs
from .providers.base import DiscoveryProvider, ProviderError
from .providers.registry import ProviderRegistry, UnknownProviderError
from .schemas import Candidate, DiscoveryStats

if TYPE_CHECKING:
    import asyncpg

_MAX_PAGES_PER_PROVIDER_QUERY = 3


@dataclass(frozen=True)
class CandidateAssessment:
    """Read-only outcome for one candidate before any persistence decision."""

    candidate: Candidate
    suppression: SuppressionResult
    dedup: DedupResult | None

    @property
    def is_suppressed(self) -> bool:
        return self.suppression.matched

    @property
    def is_new(self) -> bool:
        return self.dedup is not None and self.dedup.kind is MatchKind.NEW

    @property
    def needs_manual_review(self) -> bool:
        return self.dedup is not None and self.dedup.kind in {
            MatchKind.PHONE_ONLY,
            MatchKind.AMBIGUOUS,
        }


@dataclass(frozen=True)
class DiscoveryQueryError:
    """One provider failure retained in the structured discovery report."""

    provider: str
    query_key: str
    error_type: str
    message: str
    status_code: int | None = None


@dataclass(frozen=True)
class DiscoveryReport:
    """Structured, non-persisting output of one discovery batch."""

    scope: DiscoveryScope
    queries: tuple[PlannedQuery, ...]
    candidates: tuple[CandidateAssessment, ...]
    stats: DiscoveryStats
    errors: tuple[DiscoveryQueryError, ...] = ()
    missing_city_ids: tuple[int, ...] = ()

    @property
    def new_candidates(self) -> tuple[CandidateAssessment, ...]:
        return tuple(
            assessment
            for assessment in self.candidates
            if assessment.is_new and not assessment.is_suppressed
        )

    @property
    def review_candidates(self) -> tuple[CandidateAssessment, ...]:
        return tuple(
            assessment
            for assessment in self.candidates
            if assessment.needs_manual_review and not assessment.is_suppressed
        )


async def assess_candidate(
    conn: asyncpg.Connection,
    candidate: Candidate,
) -> CandidateAssessment:
    """Check suppression first, then match against existing businesses."""

    entries = await repository.load_suppression_entries(conn, candidate)
    suppression = match_suppression(candidate, entries)
    if suppression.matched:
        return CandidateAssessment(candidate, suppression, None)

    existing = await repository.find_matching_businesses(conn, candidate)
    dedup = match_candidate(candidate, existing)
    return CandidateAssessment(candidate, suppression, dedup)


async def assess_candidates(
    conn: asyncpg.Connection,
    candidates: Iterable[Candidate],
) -> list[CandidateAssessment]:
    """Assess candidates in input order without writing to the database."""

    return [await assess_candidate(conn, candidate) for candidate in candidates]


def _strong_keys(candidate: Candidate) -> tuple[str, ...]:
    keys: list[str] = []
    place_id = (candidate.place_id or "").strip()
    domain = (candidate.canonical_domain or "").strip().lower()
    external_ref = (candidate.external_ref or "").strip()
    source = (candidate.source or "").strip().lower()

    if place_id:
        keys.append(f"place:{place_id}")
    if domain:
        keys.append(f"domain:{domain}")
    if external_ref and source:
        keys.append(f"ref:{source}:{external_ref}")
    return tuple(dict.fromkeys(keys))


def _provider_error(
    provider: str,
    query_key: str,
    exc: ProviderError,
) -> DiscoveryQueryError:
    return DiscoveryQueryError(
        provider=provider,
        query_key=query_key,
        error_type=type(exc).__name__,
        message=str(exc),
        status_code=exc.status_code,
    )


async def run_discovery(
    conn: asyncpg.Connection,
    *,
    country: str,
    niche: str,
    city_ids: list[int] | None = None,
    all_cities: bool = False,
    registry: ProviderRegistry | None = None,
    provider: DiscoveryProvider | None = None,
    fanout_settings: FanoutSettings | None = None,
    grid_settings: GridSettings | None = None,
) -> DiscoveryReport:
    """Run discovery without persisting businesses or publishing events.

    Supply either one injected ``provider`` or a ``registry``. A registry is
    resolved through ``resolve_all`` so every provider configured for the
    country/niche pair can contribute. Providers created by the registry are
    closed before the report is returned.
    """

    if provider is not None and registry is not None:
        raise ValueError("pass either provider or registry, not both")

    validated = await validate_market_scope(
        conn,
        country,
        niche,
        city_ids=city_ids,
        all_cities=all_cities,
    )
    scope = DiscoveryScope(validated.country, validated.niche)

    keywords = await repository.load_enabled_keywords(conn, scope.niche)
    market_inputs = await load_market_inputs(
        conn,
        validated.city_ids,
        country=scope.country,
    )
    queries = expand_queries(
        scope,
        keywords,
        market_inputs.cities,
        market_inputs.districts,
        settings=fanout_settings,
        grid_settings=grid_settings,
    )

    if not queries:
        return DiscoveryReport(
            scope=scope,
            queries=(),
            candidates=(),
            stats=DiscoveryStats(),
            missing_city_ids=market_inputs.missing_city_ids,
        )

    providers_owned = provider is None
    if provider is not None:
        providers = [provider]
    else:
        if registry is None:
            raise ValueError("pass provider or registry")
        providers = registry.resolve_all(scope.country, scope.niche)
        if not providers:
            raise UnknownProviderError(
                f"no discovery provider available for country={scope.country!r} "
                f"niche={scope.niche!r}"
            )

    queries_executed = 0
    provider_calls = 0
    raw_results = 0
    normalized = 0
    duplicates = 0
    suppressed = 0
    errors: list[DiscoveryQueryError] = []

    unique_candidates: list[Candidate] = []
    seen_strong_keys: set[str] = set()

    try:
        for planned in queries:
            queries_executed += 1
            for current_provider in providers:
                metadata = getattr(current_provider, "metadata", None)
                provider_name = getattr(
                    metadata,
                    "name",
                    type(current_provider).__name__,
                )
                cursor = start_cursor(planned)

                while cursor.pages_fetched < _MAX_PAGES_PER_PROVIDER_QUERY:
                    request = next_page_request(planned, cursor)
                    if request is None:
                        break

                    query = planned.to_discovery_query(request)
                    try:
                        page = await current_provider.search(query)
                    except ProviderError as exc:
                        errors.append(
                            _provider_error(provider_name, planned.query_key, exc)
                        )
                        break

                    provider_calls += 1
                    raw_results += page.raw_result_count
                    normalized += len(page.candidates)

                    for candidate in page.candidates:
                        strong_keys = _strong_keys(candidate)
                        if strong_keys and any(
                            key in seen_strong_keys for key in strong_keys
                        ):
                            duplicates += 1
                            continue

                        seen_strong_keys.update(strong_keys)
                        unique_candidates.append(candidate)

                    cursor = advance_cursor(
                        planned,
                        cursor,
                        next_page_token=page.next_page_token,
                        result_count=len(page.candidates),
                    )
    finally:
        if providers_owned:
            for current_provider in providers:
                await current_provider.close()

    assessments: list[CandidateAssessment] = []
    for candidate in unique_candidates:
        assessment = await assess_candidate(conn, candidate)
        assessments.append(assessment)
        if assessment.is_suppressed:
            suppressed += 1
        elif (
            assessment.dedup is not None
            and assessment.dedup.kind is not MatchKind.NEW
        ):
            duplicates += 1

    return DiscoveryReport(
        scope=scope,
        queries=queries,
        candidates=tuple(assessments),
        stats=DiscoveryStats(
            queries_executed=queries_executed,
            provider_calls=provider_calls,
            raw_results=raw_results,
            normalized=normalized,
            duplicates=duplicates,
            suppressed=suppressed,
            stored=0,
        ),
        errors=tuple(errors),
        missing_city_ids=market_inputs.missing_city_ids,
    )


discover = run_discovery


def build_google_places_registry(
    *,
    api_key: str | None = None,
    settings_obj: Any | None = None,
) -> ProviderRegistry:
    """Build the default Google Places registry from shared settings."""

    from app.core.config import get_settings
    from .providers.google_places import GooglePlacesConfig, GooglePlacesProvider

    runtime_settings = settings_obj if settings_obj is not None else get_settings()
    resolved_key = api_key or runtime_settings.GOOGLE_PLACES_API_KEY
    if not resolved_key:
        raise ValueError("GOOGLE_PLACES_API_KEY is not configured")

    registry = ProviderRegistry()
    registry.register_provider(
        "google_places",
        lambda: GooglePlacesProvider(GooglePlacesConfig(api_key=resolved_key)),
    )
    return registry


build_default_registry = build_google_places_registry
