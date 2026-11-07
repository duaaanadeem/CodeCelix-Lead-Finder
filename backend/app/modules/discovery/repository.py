"""Database queries for businesses, niche_keywords, suppression_list. OWNER: Huzaifa.

This stage is read-only. Business writes are intentionally deferred until the
Google storage policy and the inspector/event ownership contracts are settled:
``businesses.name`` is NOT NULL, so a Google-only candidate cannot be persisted
without inventing or persisting restricted provider content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .dedup import (
    CandidateLike,
    ExistingBusiness,
    SuppressionEntry,
    SuppressionKind,
    suppression_key,
)
from .fanout import KeywordRecord
from .normalization import normalize_domain, normalize_e164, normalize_whitespace

if TYPE_CHECKING:
    import asyncpg


def _clean_text(value: str | None) -> str | None:
    return normalize_whitespace(value)


def _candidate_dedup_values(
    candidate: CandidateLike,
) -> tuple[str | None, str | None, str | None, str | None, str | None]:
    place_id = _clean_text(getattr(candidate, "place_id", None))

    source = _clean_text(getattr(candidate, "source", None))
    if source is not None:
        source = source.lower()

    external_ref = _clean_text(getattr(candidate, "external_ref", None))

    domain = normalize_domain(getattr(candidate, "canonical_domain", None))
    if domain is None:
        domain = normalize_domain(getattr(candidate, "website_url", None))

    phone = normalize_e164(getattr(candidate, "phone_e164", None))

    return place_id, domain, external_ref, source, phone


async def load_enabled_keywords(
    conn: asyncpg.Connection,
    niche: str,
) -> list[KeywordRecord]:
    """Load enabled keyword packs for one niche."""

    rows = await conn.fetch(
        """
        select niche, language, keyword, applies_to_countries
        from niche_keywords
        where niche = $1 and enabled
        order by language, id
        """,
        niche,
    )
    return [
        KeywordRecord(
            niche=row["niche"],
            language=row["language"],
            keyword=row["keyword"],
            applies_to_countries=row["applies_to_countries"],
            enabled=True,
        )
        for row in rows
    ]


async def find_matching_businesses(
    conn: asyncpg.Connection,
    candidate: CandidateLike,
) -> list[ExistingBusiness]:
    """Load existing businesses that match any usable candidate dedup key."""

    place_id, domain, external_ref, source, phone = _candidate_dedup_values(candidate)

    if not (place_id or domain or (external_ref and source) or phone):
        return []

    rows = await conn.fetch(
        """
        select id::text as business_id,
               place_id,
               canonical_domain,
               external_ref,
               source,
               phone_e164
        from businesses
        where ($1::text is not null and place_id = $1)
           or ($2::text is not null and canonical_domain = $2)
           or ($3::text is not null and source = $4 and external_ref = $3)
           or ($5::text is not null and phone_e164 = $5)
        order by first_seen_at, id
        """,
        place_id,
        domain,
        external_ref,
        source,
        phone,
    )

    return [
        ExistingBusiness(
            business_id=row["business_id"],
            place_id=row["place_id"],
            canonical_domain=row["canonical_domain"],
            external_ref=row["external_ref"],
            source=row["source"],
            phone_e164=row["phone_e164"],
        )
        for row in rows
    ]


async def load_suppression_entries(
    conn: asyncpg.Connection,
    candidate: CandidateLike,
) -> list[SuppressionEntry]:
    """Load suppression rows for the candidate's normalized identity keys."""

    pairs: list[tuple[str, str]] = []
    checks = (
        (SuppressionKind.PLACE_ID, getattr(candidate, "place_id", None)),
        (
            SuppressionKind.DOMAIN,
            getattr(candidate, "canonical_domain", None)
            or getattr(candidate, "website_url", None),
        ),
        (SuppressionKind.PHONE, getattr(candidate, "phone_e164", None)),
    )

    for kind, value in checks:
        pair = suppression_key(kind, value)
        if pair is not None and pair not in pairs:
            pairs.append(pair)

    if not pairs:
        return []

    kinds = [kind for kind, _ in pairs]
    value_hashes = [value_hash for _, value_hash in pairs]

    rows = await conn.fetch(
        """
        select kind, value_hash::text as value_hash
        from suppression_list
        where (kind, value_hash::text) in (
          select input.kind, input.value_hash
          from unnest($1::text[], $2::text[]) as input(kind, value_hash)
        )
        order by kind, value_hash
        """,
        kinds,
        value_hashes,
    )

    return [
        SuppressionEntry(kind=row["kind"], value_hash=row["value_hash"])
        for row in rows
    ]


def _execute_count(status: str) -> int:
    try:
        return int(str(status).strip().split()[-1])
    except (IndexError, TypeError, ValueError):
        return 0


async def create_suppression_entry(
    conn: asyncpg.Connection,
    kind: SuppressionKind | str,
    value: str | None,
    *,
    reason: str | None = None,
    created_by: str | None = None,
) -> bool:
    """Insert one hashed suppression entry; return ``False`` when it exists.

    The database stores only the normalized SHA-256 digest. The single
    ``INSERT ... ON CONFLICT DO NOTHING`` is atomic, so no explicit transaction
    is needed for one entry.
    """

    pair = suppression_key(kind, value)
    if pair is None:
        raise ValueError("suppression value cannot be normalized for its kind")

    kind_code, value_hash = pair
    row = await conn.fetchrow(
        """
        insert into suppression_list (kind, value_hash, reason, created_by)
        values ($1, $2, $3, $4::uuid)
        on conflict (kind, value_hash) do nothing
        returning id
        """,
        kind_code,
        value_hash,
        reason,
        created_by,
    )
    return row is not None


async def delete_suppression_entry(
    conn: asyncpg.Connection,
    kind: SuppressionKind | str,
    value: str | None,
) -> bool:
    """Delete one suppression entry by normalized kind and value."""

    pair = suppression_key(kind, value)
    if pair is None:
        return False

    kind_code, value_hash = pair
    status = await conn.execute(
        """
        delete from suppression_list
        where kind = $1 and value_hash = $2
        """,
        kind_code,
        value_hash,
    )
    return _execute_count(status) > 0


add_suppression_entry = create_suppression_entry
remove_suppression_entry = delete_suppression_entry
