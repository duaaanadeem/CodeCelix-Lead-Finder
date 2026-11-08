"""Policy-gated business persistence for discovered candidates.

Discovery owns creating or reusing permanent ``businesses`` rows. Google Places
candidates may reuse an existing business found by a strong identity, but a new
Google-only row remains blocked: Google permits permanent storage of
``place_id`` only, while ``businesses`` requires ``name`` plus approved
``country``/``niche`` scope. A future Google creation path needs an explicit
policy decision or an approved non-Google permanent source for the same
business.

Non-Google candidates are persisted only when Market/search has supplied the
scope and the candidate carries a strong identity (canonical domain or
source + external reference). Phone-only and ambiguous matches are returned for
manual review and are never auto-merged.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from . import repository
from .dedup import ExistingBusiness, MatchKind, match_candidate, match_suppression
from .normalization import (
    normalize_country_code,
    normalize_domain,
    normalize_niche_code,
    normalize_whitespace,
)
from .schemas import Candidate

if TYPE_CHECKING:
    import asyncpg

_GOOGLE_SOURCE = "google_places"
_TRANSIENT_GOOGLE_FIELDS = (
    "name",
    "address",
    "website_url",
    "canonical_domain",
    "phone",
    "phone_e164",
    "external_ref",
    "lat",
    "lng",
    "maps_url",
    "provider_metadata",
)


@dataclass(frozen=True)
class BusinessPersistencePlan:
    """Source policy plus the approved scope for one candidate."""

    source: str
    place_id: str | None
    country: str | None
    city: str | None
    city_geoname_id: int | None
    niche: str | None
    can_persist: bool
    blockers: tuple[str, ...]
    transient_fields: tuple[str, ...] = ()


class BusinessPersistenceStatus(str, Enum):
    CREATED = "created"
    EXISTING = "existing"
    SUPPRESSED = "suppressed"
    UNRESOLVED = "unresolved"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class BusinessPersistenceOutcome:
    """Explicit result of one persistence attempt.

    ``business_id`` is populated only for ``CREATED`` and ``EXISTING``. A
    caller may hand that ID to inspection. ``UNRESOLVED`` and ``BLOCKED`` never
    carry an ID because no safe permanent identity exists yet.
    """

    status: BusinessPersistenceStatus
    business_id: str | None = None
    reason: str = ""
    match_kind: MatchKind | None = None
    matched_business_ids: tuple[str, ...] = ()
    blockers: tuple[str, ...] = ()

    @property
    def can_inspect(self) -> bool:
        return self.business_id is not None and self.status in {
            BusinessPersistenceStatus.CREATED,
            BusinessPersistenceStatus.EXISTING,
        }

    @property
    def created(self) -> bool:
        return self.status is BusinessPersistenceStatus.CREATED


BusinessPersistenceResult = BusinessPersistenceOutcome


def _candidate_domain(candidate: Candidate) -> str | None:
    return normalize_domain(candidate.canonical_domain) or normalize_domain(
        candidate.website_url
    )


def prepare_business_persistence(
    candidate: Candidate,
    *,
    country: str | None = None,
    niche: str | None = None,
    city: str | None = None,
    city_geoname_id: int | None = None,
) -> BusinessPersistencePlan:
    """Build a non-writing persistence plan for one candidate.

    Scope values must come from approved Market/search context. Candidate
    country/niche values are deliberately not used as a fallback.
    """

    place_id = (candidate.place_id or "").strip() or None
    source = candidate.source.strip().lower()
    country_code = normalize_country_code(country)
    niche_code = normalize_niche_code(niche)
    city_text = normalize_whitespace(city)
    if city_geoname_id is not None and city_geoname_id < 1:
        raise ValueError("city_geoname_id must be positive")

    blockers: list[str] = []
    transient_fields: tuple[str, ...] = ()

    if not source:
        blockers.append("business_source_required")
    if not normalize_whitespace(candidate.name):
        blockers.append("business_name_required")

    if source == _GOOGLE_SOURCE:
        transient_fields = _TRANSIENT_GOOGLE_FIELDS
        blockers.append("google_places_terms_allow_permanent_place_id_only")
        blockers.append(
            "google_places_permanent_business_creation_requires_approved_non_google_source"
        )
        blockers.append("businesses_requires_name_country_niche")
        if not place_id:
            blockers.append("candidate_has_no_google_place_id")
        can_persist = False
    else:
        domain = _candidate_domain(candidate)
        external_ref = (candidate.external_ref or "").strip()
        has_strong_identity = bool(domain or (external_ref and source))
        if not has_strong_identity:
            blockers.append("candidate_requires_strong_identity_for_creation")
        if country_code is None or niche_code is None:
            blockers.append("approved_country_niche_scope_required")
        can_persist = not blockers

    return BusinessPersistencePlan(
        source=source,
        place_id=place_id,
        country=country_code,
        city=city_text,
        city_geoname_id=city_geoname_id,
        niche=niche_code,
        can_persist=can_persist,
        blockers=tuple(dict.fromkeys(blockers)),
        transient_fields=transient_fields,
    )


def _unique_businesses(
    businesses: tuple[ExistingBusiness, ...] | list[ExistingBusiness],
) -> tuple[ExistingBusiness, ...]:
    seen: set[str] = set()
    unique: list[ExistingBusiness] = []
    for business in businesses:
        if business.business_id in seen:
            continue
        seen.add(business.business_id)
        unique.append(business)
    return tuple(unique)


def _blocked_outcome(
    *,
    reason: str,
    blockers: tuple[str, ...],
    match_kind: MatchKind | None = None,
) -> BusinessPersistenceOutcome:
    return BusinessPersistenceOutcome(
        status=BusinessPersistenceStatus.BLOCKED,
        reason=reason,
        match_kind=match_kind,
        blockers=blockers,
    )


async def persist_business_candidate(
    conn: asyncpg.Connection,
    candidate: Candidate,
    *,
    country: str | None,
    niche: str | None,
    city: str | None = None,
    city_geoname_id: int | None = None,
) -> BusinessPersistenceOutcome:
    """Create or reuse one permanent business inside a database transaction.

    The transaction covers suppression, matching, insert, and conflict
    resolution. Google candidates are matched with ``external_ref`` ignored so
    the provider's Google ID cannot become a second permanent identity.
    """

    source = candidate.source.strip().lower()
    plan = prepare_business_persistence(
        candidate,
        country=country,
        niche=niche,
        city=city,
        city_geoname_id=city_geoname_id,
    )

    matching_candidate = candidate
    if source == _GOOGLE_SOURCE and candidate.external_ref is not None:
        matching_candidate = candidate.model_copy(update={"external_ref": None})

    async with conn.transaction():
        entries = await repository.load_suppression_entries(conn, matching_candidate)
        suppression = match_suppression(matching_candidate, entries)
        if suppression.matched:
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.SUPPRESSED,
                reason="candidate matched an active suppression entry",
            )

        existing = await repository.find_matching_businesses(
            conn,
            matching_candidate,
            include_external_ref=source != _GOOGLE_SOURCE,
        )
        dedup = match_candidate(matching_candidate, existing)

        if dedup.kind is MatchKind.MATCHED:
            business = dedup.business
            if business is None:
                return _blocked_outcome(
                    reason="matched result did not contain a business",
                    blockers=("business_match_missing_business",),
                    match_kind=dedup.kind,
                )
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.EXISTING,
                business_id=business.business_id,
                reason=dedup.reason,
                match_kind=dedup.kind,
                matched_business_ids=(business.business_id,),
            )

        if dedup.kind in {MatchKind.PHONE_ONLY, MatchKind.AMBIGUOUS}:
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.UNRESOLVED,
                reason=dedup.reason,
                match_kind=dedup.kind,
                matched_business_ids=tuple(
                    business.business_id for business in dedup.matches
                ),
            )

        if dedup.kind is MatchKind.NO_KEYS:
            return _blocked_outcome(
                reason=dedup.reason,
                blockers=("candidate_has_no_dedup_key",),
                match_kind=dedup.kind,
            )

        if not plan.can_persist:
            return _blocked_outcome(
                reason="candidate cannot be safely persisted under current policy",
                blockers=plan.blockers or ("business_persistence_blocked",),
                match_kind=dedup.kind,
            )

        if plan.country is None or plan.niche is None:
            return _blocked_outcome(
                reason="approved country and niche scope are required",
                blockers=("approved_country_niche_scope_required",),
                match_kind=dedup.kind,
            )

        canonical_domain = _candidate_domain(candidate)
        created_id = await repository.insert_business_if_absent(
            conn,
            name=candidate.name,
            source=source,
            country=plan.country,
            niche=plan.niche,
            place_id=None,
            canonical_domain=canonical_domain,
            external_ref=candidate.external_ref,
            website_url=candidate.website_url,
            phone_e164=candidate.phone_e164,
            city=plan.city,
            city_geoname_id=plan.city_geoname_id,
            address=candidate.address,
            lat=candidate.lat,
            lng=candidate.lng,
            maps_url=candidate.maps_url,
        )
        if created_id is not None:
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.CREATED,
                business_id=created_id,
                reason="business created from an approved permanent source",
                match_kind=dedup.kind,
            )

        conflict_matches = _unique_businesses(
            await repository.find_businesses_by_strong_identity(
                conn,
                place_id=None,
                canonical_domain=canonical_domain,
                source=source,
                external_ref=candidate.external_ref,
            )
        )
        if len(conflict_matches) == 1:
            business = conflict_matches[0]
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.EXISTING,
                business_id=business.business_id,
                reason="unique constraint conflict reused the existing business",
                match_kind=MatchKind.MATCHED,
                matched_business_ids=(business.business_id,),
            )
        if len(conflict_matches) > 1:
            return BusinessPersistenceOutcome(
                status=BusinessPersistenceStatus.UNRESOLVED,
                reason="unique constraint conflict matched multiple businesses",
                match_kind=MatchKind.AMBIGUOUS,
                matched_business_ids=tuple(
                    business.business_id for business in conflict_matches
                ),
            )
        return _blocked_outcome(
            reason="unique constraint conflict could not be resolved safely",
            blockers=("business_unique_conflict_unresolved",),
            match_kind=dedup.kind,
        )


persist_candidate = persist_business_candidate
