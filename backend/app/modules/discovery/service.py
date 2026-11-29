"""Discovery batch service: market input -> provider candidates -> assessments.

The service orchestrates the contract-independent discovery pipeline:

1. validate the country/niche/city scope through Market,
2. load enabled keyword packs and Market city/district records,
3. expand deterministic provider queries (with optional no-district grid),
4. run every selected provider through the provider interface,
5. deduplicate in-run provider results and assess suppression/DB dedup.

The base pipeline deliberately performs no business writes, event publishing,
worker/job association, or cursor persistence. The job-aware entry point adds
caller-supplied job association, policy-gated business persistence, and pure
inspection-handoff construction. It still performs no queue dispatch, event
publishing, Search-owned table writes, or cursor persistence.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import ValidationError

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
from .handoff import build_inspection_handoff
from .market import load_market_inputs
from .persistence import (
    BusinessPersistenceOutcome,
    persist_business_candidate,
)
from .providers.base import DiscoveryProvider, ProviderError
from .providers.registry import ProviderRegistry, UnknownProviderError
from .resilience import CircuitOpenError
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


@dataclass(frozen=True)
class DiscoveryJobCandidateResult:
    """Persistence and inspection-handoff outcome for one job candidate."""

    candidate: Candidate
    persistence_outcome: BusinessPersistenceOutcome
    inspection_handoff: dict[str, Any] | None = None
    handoff_error: str | None = None

    @property
    def business_id(self) -> str | None:
        return self.persistence_outcome.business_id

    @property
    def blockers(self) -> tuple[str, ...]:
        blockers = list(self.persistence_outcome.blockers)
        if self.handoff_error is not None:
            blockers.append("inspection_handoff_invalid")
        return tuple(dict.fromkeys(blockers))

    @property
    def can_inspect(self) -> bool:
        return (
            self.persistence_outcome.can_inspect
            and self.inspection_handoff is not None
        )


@dataclass(frozen=True)
class DiscoveryJobReport:
    """Job-associated discovery, persistence, and handoff results."""

    job_id: UUID
    discovery: DiscoveryReport
    candidates: tuple[DiscoveryJobCandidateResult, ...]

    @property
    def business_ids(self) -> tuple[str, ...]:
        return tuple(
            result.business_id
            for result in self.candidates
            if result.business_id is not None
        )

    @property
    def inspection_handoffs(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            result.inspection_handoff
            for result in self.candidates
            if result.inspection_handoff is not None
        )

    @property
    def inspectable(self) -> tuple[DiscoveryJobCandidateResult, ...]:
        return tuple(
            result for result in self.candidates if result.can_inspect
        )

    @property
    def blocked(self) -> tuple[DiscoveryJobCandidateResult, ...]:
        return tuple(
            result for result in self.candidates if not result.can_inspect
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
    exc: ProviderError | CircuitOpenError,
) -> DiscoveryQueryError:
    return DiscoveryQueryError(
        provider=provider,
        query_key=query_key,
        error_type=type(exc).__name__,
        message=str(exc),
        status_code=getattr(exc, "status_code", None),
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
    on_progress: Callable[[dict[str, Any]], Awaitable[bool | None]] | None = None,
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
        total_queries = len(queries)
        stop_early = False
        if on_progress is not None:
            keep_going = await on_progress(
                {
                    "status": "DISCOVERING",
                    "queries_executed": 0,
                    "total_queries": total_queries,
                    "candidates_found": 0,
                    "current_city": queries[0].city if queries else None,
                }
            )
            if keep_going is False:
                stop_early = True

        for planned in queries:
            if stop_early:
                break
            queries_executed += 1
            for current_provider in providers:
                if stop_early:
                    break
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
                    except (ProviderError, CircuitOpenError) as exc:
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

                    if on_progress is not None:
                        keep_going = await on_progress(
                            {
                                "status": "DISCOVERING",
                                "queries_executed": queries_executed,
                                "total_queries": total_queries,
                                "candidates_found": len(unique_candidates),
                                "current_city": planned.city,
                                "provider": provider_name,
                            }
                        )
                        if keep_going is False:
                            stop_early = True
                            break

                    cursor = advance_cursor(
                        planned,
                        cursor,
                        next_page_token=page.next_page_token,
                        result_count=len(page.candidates),
                    )
            if on_progress is not None and not stop_early:
                keep_going = await on_progress(
                    {
                        "status": "DISCOVERING",
                        "queries_executed": queries_executed,
                        "total_queries": total_queries,
                        "candidates_found": len(unique_candidates),
                        "current_city": planned.city,
                    }
                )
                if keep_going is False:
                    stop_early = True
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


def _job_uuid(job_id: str | UUID) -> UUID:
    if isinstance(job_id, UUID):
        return job_id
    try:
        return UUID(str(job_id))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("job_id must be a valid UUID") from exc


async def run_discovery_for_job(
    conn: asyncpg.Connection,
    *,
    job_id: str | UUID,
    country: str,
    niche: str,
    city_ids: list[int] | None = None,
    all_cities: bool = False,
    registry: ProviderRegistry | None = None,
    provider: DiscoveryProvider | None = None,
    fanout_settings: FanoutSettings | None = None,
    grid_settings: GridSettings | None = None,
    on_progress: Callable[[dict[str, Any]], Awaitable[bool | None]] | None = None,
) -> DiscoveryJobReport:
    """Run discovery for one caller-supplied job and persist reusable businesses.

    The caller normally supplies ``job_id`` and the approved scope from Search.
    This function never generates identifiers, writes Search-owned tables,
    publishes events, or enqueues inspection work.
    """

    job_uuid = _job_uuid(job_id)
    discovery_kwargs: dict[str, Any] = {
        "country": country,
        "niche": niche,
        "city_ids": city_ids,
        "all_cities": all_cities,
        "registry": registry,
        "provider": provider,
        "fanout_settings": fanout_settings,
        "grid_settings": grid_settings,
    }
    if on_progress is not None:
        discovery_kwargs["on_progress"] = on_progress
    report = await run_discovery(conn, **discovery_kwargs)

    results: list[DiscoveryJobCandidateResult] = []
    total_candidates = len(report.candidates)
    total_queries = len(report.queries)
    for idx, assessment in enumerate(report.candidates, start=1):
        candidate = assessment.candidate
        outcome = await persist_business_candidate(
            conn,
            candidate,
            country=report.scope.country,
            niche=report.scope.niche,
            city=candidate.city,
            city_geoname_id=candidate.city_geoname_id,
        )

        handoff: dict[str, Any] | None = None
        handoff_error: str | None = None
        if outcome.can_inspect and outcome.business_id is not None:
            approved_candidate = candidate.model_copy(
                update={
                    "country": report.scope.country,
                    "niche": report.scope.niche,
                }
            )
            try:
                handoff = build_inspection_handoff(
                    approved_candidate,
                    job_id=job_uuid,
                    business_id=outcome.business_id,
                ).to_payload()
            except ValidationError as exc:
                handoff_error = str(exc)

        results.append(
            DiscoveryJobCandidateResult(
                candidate=candidate,
                persistence_outcome=outcome,
                inspection_handoff=handoff,
                handoff_error=handoff_error,
            )
        )
        if on_progress is not None and (idx % 20 == 0 or idx == total_candidates):
            await on_progress(
                {
                    "status": "SAVING_CANDIDATES",
                    "queries_executed": total_queries,
                    "total_queries": total_queries,
                    "candidates_found": total_candidates,
                    "saved_candidates": idx,
                }
            )

    return DiscoveryJobReport(
        job_id=job_uuid,
        discovery=report,
        candidates=tuple(results),
    )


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


def build_overpass_registry(
    *,
    base_url: str | None = None,
    settings_obj: Any | None = None,
) -> ProviderRegistry:
    """Build an OpenStreetMap Overpass registry from shared settings."""

    from app.core.config import get_settings
    from .providers.overpass import OverpassConfig, OverpassProvider

    runtime_settings = settings_obj if settings_obj is not None else get_settings()
    resolved_url = (
        base_url
        or getattr(runtime_settings, "OVERPASS_API_URL", None)
        or "https://overpass-api.de/api/interpreter"
    )

    registry = ProviderRegistry()
    registry.register_provider(
        "osm",
        lambda: OverpassProvider(OverpassConfig(base_url=resolved_url)),
    )
    return registry


def build_default_registry(
    *,
    api_key: str | None = None,
    settings_obj: Any | None = None,
) -> ProviderRegistry:
    """Build the default discovery provider registry from shared settings.

    When ``DISCOVERY_PROVIDERS`` is ``auto`` (the default), Google Places is
    registered first whenever ``GOOGLE_PLACES_API_KEY`` is configured, and
    OpenStreetMap Overpass (``osm``) is always registered as a keyless
    supplement/fallback.
    """

    from app.core.config import get_settings
    from .providers.google_places import GooglePlacesConfig, GooglePlacesProvider
    from .providers.overpass import OverpassConfig, OverpassProvider

    runtime_settings = settings_obj if settings_obj is not None else get_settings()
    resolved_key = api_key or getattr(runtime_settings, "GOOGLE_PLACES_API_KEY", None)
    resolved_overpass_url = (
        getattr(runtime_settings, "OVERPASS_API_URL", None)
        or "https://overpass-api.de/api/interpreter"
    )
    raw_providers = (
        getattr(runtime_settings, "DISCOVERY_PROVIDERS", "auto") or "auto"
    ).strip()

    registry = ProviderRegistry()
    if raw_providers.lower() == "auto":
        if resolved_key:
            registry.register_provider(
                "google_places",
                lambda: GooglePlacesProvider(GooglePlacesConfig(api_key=resolved_key)),
            )
        registry.register_provider(
            "osm",
            lambda: OverpassProvider(OverpassConfig(base_url=resolved_overpass_url)),
        )
        return registry

    selected = [item.strip().lower() for item in raw_providers.split(",") if item.strip()]
    if not selected:
        raise ValueError("DISCOVERY_PROVIDERS must list at least one provider")

    for name in selected:
        if name == "google_places":
            if not resolved_key:
                raise ValueError("GOOGLE_PLACES_API_KEY is not configured")
            registry.register_provider(
                "google_places",
                lambda: GooglePlacesProvider(GooglePlacesConfig(api_key=resolved_key)),
            )
        elif name in {"osm", "overpass"}:
            registry.register_provider(
                "osm",
                lambda: OverpassProvider(OverpassConfig(base_url=resolved_overpass_url)),
            )
        else:
            raise ValueError(f"Unsupported discovery provider: {name!r}")

    return registry
