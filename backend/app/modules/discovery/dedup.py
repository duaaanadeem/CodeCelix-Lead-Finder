"""Pure deduplication and suppression matching. OWNER: Muhammad Huzaifa Yousaf.

Stage B accepts injected existing-business records and returns an explicit
outcome. It never performs SQL or persists anything. Phone numbers are treated
as a review signal, not as proof of identity: a phone-only match is never
automatically merged.

Suppression hashes follow the database convention in ``suppression_list``:
SHA-256 hex of the normalized value, where the kind is DOMAIN, PHONE, EMAIL, or
PLACE_ID.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol, runtime_checkable

from .normalization import normalize_domain, normalize_e164

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_STRONG_KEYS = frozenset({"place_id", "canonical_domain", "external_ref"})


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(str(value).split())
    return normalized or None


@runtime_checkable
class CandidateLike(Protocol):
    """Minimal candidate surface needed for matching."""

    place_id: str | None
    external_ref: str | None
    canonical_domain: str | None
    website_url: str | None
    source: str
    phone_e164: str | None


@dataclass(frozen=True)
class ExistingBusiness:
    """Injected representation of an existing ``businesses`` row."""

    business_id: str
    place_id: str | None = None
    canonical_domain: str | None = None
    external_ref: str | None = None
    source: str | None = None
    phone_e164: str | None = None

    def __post_init__(self) -> None:
        business_id = _clean_text(self.business_id)
        if business_id is None:
            raise ValueError("business_id must not be empty")

        place_id = _clean_text(self.place_id)
        external_ref = _clean_text(self.external_ref)
        source = _clean_text(self.source)
        if source is not None:
            source = source.lower()

        domain: str | None = None
        if self.canonical_domain is not None:
            domain = normalize_domain(self.canonical_domain)
            if domain is None:
                raise ValueError("canonical_domain must be a valid domain")

        phone: str | None = None
        if self.phone_e164 is not None:
            phone = normalize_e164(self.phone_e164)
            if phone is None:
                raise ValueError("phone_e164 must satisfy the database E.164 constraint")

        object.__setattr__(self, "business_id", business_id)
        object.__setattr__(self, "place_id", place_id)
        object.__setattr__(self, "canonical_domain", domain)
        object.__setattr__(self, "external_ref", external_ref)
        object.__setattr__(self, "source", source)
        object.__setattr__(self, "phone_e164", phone)


class MatchKind(str, Enum):
    NEW = "new"
    MATCHED = "matched"
    PHONE_ONLY = "phone_only"
    AMBIGUOUS = "ambiguous"
    NO_KEYS = "no_keys"


@dataclass(frozen=True)
class KeyMatch:
    """One candidate key and the existing businesses it matched."""

    key: str
    value: str
    businesses: tuple[ExistingBusiness, ...]


@dataclass(frozen=True)
class DedupResult:
    """Explicit outcome of matching one candidate against existing businesses."""

    kind: MatchKind
    business: ExistingBusiness | None
    matches: tuple[ExistingBusiness, ...]
    key_matches: tuple[KeyMatch, ...]
    reason: str

    @property
    def merge_allowed(self) -> bool:
        return self.kind is MatchKind.MATCHED

    @property
    def is_ambiguous(self) -> bool:
        return self.kind is MatchKind.AMBIGUOUS


def _unique_businesses(
    businesses: Iterable[ExistingBusiness],
) -> tuple[ExistingBusiness, ...]:
    seen: set[str] = set()
    unique: list[ExistingBusiness] = []
    for business in businesses:
        if business.business_id in seen:
            continue
        seen.add(business.business_id)
        unique.append(business)
    return tuple(unique)


def _candidate_identity(
    candidate: CandidateLike,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    place_id = _clean_text(getattr(candidate, "place_id", None))
    external_ref = _clean_text(getattr(candidate, "external_ref", None))
    source = _clean_text(getattr(candidate, "source", None))
    if source is not None:
        source = source.lower()

    domain = normalize_domain(getattr(candidate, "canonical_domain", None))
    if domain is None:
        domain = normalize_domain(getattr(candidate, "website_url", None))

    phone = normalize_e164(getattr(candidate, "phone_e164", None))

    return place_id, domain, external_ref, source, phone


def _matching_businesses(
    existing: Iterable[ExistingBusiness],
    predicate,
) -> tuple[ExistingBusiness, ...]:
    return tuple(business for business in existing if predicate(business))


def match_candidate(
    candidate: CandidateLike,
    existing: Iterable[ExistingBusiness],
) -> DedupResult:
    """Match one candidate and report conflicts instead of merging silently."""

    place_id, domain, external_ref, source, phone = _candidate_identity(candidate)

    has_usable_key = bool(place_id or domain or (external_ref and source) or phone)
    if not has_usable_key:
        return DedupResult(
            kind=MatchKind.NO_KEYS,
            business=None,
            matches=(),
            key_matches=(),
            reason="candidate has no usable deduplication key",
        )

    businesses = _unique_businesses(existing)
    key_matches: list[KeyMatch] = []

    if place_id is not None:
        matches = _matching_businesses(
            businesses, lambda business: business.place_id == place_id
        )
        if matches:
            key_matches.append(KeyMatch("place_id", place_id, matches))

    if domain is not None:
        matches = _matching_businesses(
            businesses, lambda business: business.canonical_domain == domain
        )
        if matches:
            key_matches.append(KeyMatch("canonical_domain", domain, matches))

    if external_ref is not None and source is not None:
        matches = _matching_businesses(
            businesses,
            lambda business: (
                business.source == source and business.external_ref == external_ref
            ),
        )
        if matches:
            key_matches.append(KeyMatch("external_ref", external_ref, matches))

    if phone is not None:
        matches = _matching_businesses(
            businesses, lambda business: business.phone_e164 == phone
        )
        if matches:
            key_matches.append(KeyMatch("phone", phone, matches))

    all_matches = _unique_businesses(
        business for match in key_matches for business in match.businesses
    )
    strong_matches = tuple(
        match for match in key_matches if match.key in _STRONG_KEYS
    )
    strong_businesses = _unique_businesses(
        business for match in strong_matches for business in match.businesses
    )
    phone_businesses = _unique_businesses(
        business for match in key_matches if match.key == "phone" for business in match.businesses
    )

    if len(strong_businesses) > 1:
        return DedupResult(
            kind=MatchKind.AMBIGUOUS,
            business=None,
            matches=all_matches,
            key_matches=tuple(key_matches),
            reason="different strong keys matched different existing businesses",
        )

    if len(strong_businesses) == 1:
        strong_business = strong_businesses[0]
        conflicting_phone = tuple(
            business
            for business in phone_businesses
            if business.business_id != strong_business.business_id
        )
        if conflicting_phone:
            return DedupResult(
                kind=MatchKind.AMBIGUOUS,
                business=None,
                matches=all_matches,
                key_matches=tuple(key_matches),
                reason="the phone number matched a different existing business",
            )

        return DedupResult(
            kind=MatchKind.MATCHED,
            business=strong_business,
            matches=all_matches,
            key_matches=tuple(key_matches),
            reason="an existing business matched by place id, domain, or external reference",
        )

    if phone_businesses:
        if len(phone_businesses) == 1:
            return DedupResult(
                kind=MatchKind.PHONE_ONLY,
                business=phone_businesses[0],
                matches=phone_businesses,
                key_matches=tuple(key_matches),
                reason="only a phone number matched; manual review is required before merging",
            )
        return DedupResult(
            kind=MatchKind.AMBIGUOUS,
            business=None,
            matches=phone_businesses,
            key_matches=tuple(key_matches),
            reason="the phone number matched multiple existing businesses",
        )

    return DedupResult(
        kind=MatchKind.NEW,
        business=None,
        matches=(),
        key_matches=(),
        reason="no existing business matched",
    )


class SuppressionKind(str, Enum):
    DOMAIN = "DOMAIN"
    PHONE = "PHONE"
    EMAIL = "EMAIL"
    PLACE_ID = "PLACE_ID"


@dataclass(frozen=True)
class SuppressionEntry:
    """One injected ``suppression_list`` row, without database access."""

    kind: str
    value_hash: str

    def __post_init__(self) -> None:
        kind = _coerce_suppression_kind(self.kind)
        value_hash = str(self.value_hash).strip().lower()
        if not _SHA256_HEX_RE.fullmatch(value_hash):
            raise ValueError("value_hash must be a SHA-256 hex digest")

        object.__setattr__(self, "kind", kind.value)
        object.__setattr__(self, "value_hash", value_hash)


@dataclass(frozen=True)
class SuppressionResult:
    matches: tuple[SuppressionEntry, ...]

    @property
    def matched(self) -> bool:
        return bool(self.matches)


def _coerce_suppression_kind(kind: SuppressionKind | str) -> SuppressionKind:
    if isinstance(kind, SuppressionKind):
        return kind
    try:
        return SuppressionKind(str(kind).strip().upper())
    except ValueError as exc:
        raise ValueError("unsupported suppression kind") from exc


def suppression_hash(
    kind: SuppressionKind | str,
    value: str | None,
) -> str | None:
    """Return SHA-256 hex of the normalized value, or ``None`` if unusable."""

    suppression_kind = _coerce_suppression_kind(kind)
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    if suppression_kind is SuppressionKind.DOMAIN:
        normalized = normalize_domain(text)
    elif suppression_kind is SuppressionKind.PHONE:
        normalized = normalize_e164(text)
    elif suppression_kind is SuppressionKind.EMAIL:
        normalized = text.lower()
        if not _EMAIL_RE.fullmatch(normalized):
            return None
    else:
        normalized = text

    if normalized is None:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def suppression_key(
    kind: SuppressionKind | str,
    value: str | None,
) -> tuple[str, str] | None:
    """Return ``(KIND, sha256_hex)`` for database-style lookups."""

    suppression_kind = _coerce_suppression_kind(kind)
    digest = suppression_hash(suppression_kind, value)
    if digest is None:
        return None
    return suppression_kind.value, digest


def match_suppression(
    candidate: CandidateLike,
    entries: Iterable[SuppressionEntry],
) -> SuppressionResult:
    """Match a candidate against injected suppression entries."""

    by_key = {
        (entry.kind, entry.value_hash): entry
        for entry in entries
    }

    checks = (
        (SuppressionKind.PLACE_ID, getattr(candidate, "place_id", None)),
        (
            SuppressionKind.DOMAIN,
            getattr(candidate, "canonical_domain", None)
            or getattr(candidate, "website_url", None),
        ),
        (SuppressionKind.PHONE, getattr(candidate, "phone_e164", None)),
    )

    matches: list[SuppressionEntry] = []
    seen: set[tuple[str, str]] = set()
    for kind, value in checks:
        key = suppression_key(kind, value)
        if key is None:
            continue
        entry = by_key.get(key)
        if entry is not None and key not in seen:
            seen.add(key)
            matches.append(entry)

    return SuppressionResult(tuple(matches))
