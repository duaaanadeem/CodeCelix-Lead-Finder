"""Place-ID-safe business persistence preparation.

Discovery does not insert businesses yet. Google terms allow the permanent
storage of the Google identity (``place_id``) but not the other Google Places
content. The active ``businesses`` schema also requires ``name``, ``country``,
and ``niche``, so persisting a Google-only candidate would require fabricated or
restricted values.

This module makes that limitation explicit and prepares the only field discovery
may safely retain across provider calls. The permanent business record remains
owned by Muhammad Hammad's inspection flow once that contract is agreed.
"""

from __future__ import annotations

from dataclasses import dataclass

from .schemas import Candidate

_GOOGLE_SOURCE = "google_places"
_TRANSIENT_GOOGLE_FIELDS = (
    "name",
    "address",
    "website_url",
    "canonical_domain",
    "phone",
    "phone_e164",
    "lat",
    "lng",
    "maps_url",
    "provider_metadata",
)


@dataclass(frozen=True)
class BusinessPersistencePlan:
    """What discovery may persist now and what must wait for inspection."""

    source: str
    place_id: str | None
    country: str | None
    city: str | None
    city_geoname_id: int | None
    niche: str | None
    can_persist: bool
    blockers: tuple[str, ...]
    transient_fields: tuple[str, ...] = ()


def prepare_business_persistence(candidate: Candidate) -> BusinessPersistencePlan:
    """Build a non-writing persistence plan for one candidate.

    ``place_id`` is normalized for future lookup only. No candidate content is
    written by this function or by the discovery service.
    """

    place_id = (candidate.place_id or "").strip() or None
    source = candidate.source.strip().lower()

    blockers: list[str] = []
    transient_fields: tuple[str, ...] = ()

    if source == _GOOGLE_SOURCE:
        transient_fields = _TRANSIENT_GOOGLE_FIELDS
        blockers.append("google_places_terms_allow_permanent_place_id_only")
    if not place_id and source == _GOOGLE_SOURCE:
        blockers.append("candidate_has_no_google_place_id")
    blockers.extend(
        (
            "businesses_requires_name_country_niche",
            "inspection_business_handoff_contract_pending",
        )
    )

    return BusinessPersistencePlan(
        source=source,
        place_id=place_id,
        country=candidate.country,
        city=candidate.city,
        city_geoname_id=candidate.city_geoname_id,
        niche=candidate.niche,
        can_persist=False,
        blockers=tuple(dict.fromkeys(blockers)),
        transient_fields=transient_fields,
    )
