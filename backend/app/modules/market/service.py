"""Market service: validate_scope(), expand_all_cities(), city autocomplete. OWNER: Omaima.

Business rules live here; SQL lives in repository.py.

Error codes (HTTP 400 unless noted), as in the build spec section 7:
  COUNTRY_NOT_SUPPORTED, NICHE_NOT_ALLOWED_FOR_COUNTRY, CITY_NOT_IN_COUNTRY, NO_CITIES_SELECTED
"""

from dataclasses import dataclass

import asyncpg

from app.core.errors import AppError, NotFoundError
from app.modules.market import repository

MAX_CITY_IDS_PER_JOB = 5000        # sanity bound on request size (USA has a few thousand cities)
DEFAULT_CITY_LIMIT = 200
MAX_CITY_LIMIT = 1000


@dataclass(frozen=True)
class ValidatedScope:
    """Result of validate_scope(): safe to store on a SearchJob."""
    country: str
    niche: str
    city_ids: list[int]
    all_cities: bool


def _normalize_code(value: str | None) -> str:
    return (value or "").strip().upper()


async def list_markets(conn: asyncpg.Connection) -> list[dict]:
    """Countries with allowed niches for the UI dropdowns (GET /v1/markets)."""
    rows = await repository.list_markets(conn)
    # a country with no allowed niche is useless in the UI
    return [
        {
            "country": r["code"],
            "country_name": r["name"],
            "calling_code": r["calling_code"],
            "niches": list(r["niches"]),
        }
        for r in rows
        if r["niches"]
    ]


async def _require_country(conn: asyncpg.Connection, country: str):
    row = await repository.get_country(conn, country)
    if row is None or not row["enabled"]:
        raise NotFoundError(f"Country '{country}' is not supported", code="COUNTRY_NOT_FOUND")
    return row


async def search_cities(
    conn: asyncpg.Connection,
    country: str,
    q: str | None = None,
    admin1: str | None = None,
    limit: int = DEFAULT_CITY_LIMIT,
) -> dict:
    """City autocomplete for one country (GET /v1/markets/{cc}/cities)."""
    country = _normalize_code(country)
    await _require_country(conn, country)
    limit = max(1, min(int(limit), MAX_CITY_LIMIT))
    rows, total = await repository.search_cities(conn, country, q=q, admin1=admin1, limit=limit)
    return {
        "cities": [
            {
                "id": r["geoname_id"],
                "name": r["name"],
                "admin1": r["admin1"],
                "admin1_code": r["admin1_code"],
                "country": r["country"],
                "lat": float(r["lat"]) if r["lat"] is not None else None,
                "lng": float(r["lng"]) if r["lng"] is not None else None,
                "population": r["population"],
            }
            for r in rows
        ],
        "total": total,
    }


async def list_regions(conn: asyncpg.Connection, country: str) -> dict:
    country = _normalize_code(country)
    await _require_country(conn, country)
    rows = await repository.list_regions(conn, country)
    return {"regions": [dict(r) for r in rows]}


async def expand_all_cities(conn: asyncpg.Connection, country: str) -> list[int]:
    """Every city id of a country (used when the user presses 'Select all cities')."""
    country = _normalize_code(country)
    await _require_country(conn, country)
    return await repository.all_city_ids(conn, country)


async def validate_scope(
    conn: asyncpg.Connection,
    country: str,
    niche: str,
    city_ids: list[int] | None = None,
    all_cities: bool = False,
) -> ValidatedScope:
    """Enforce the invariant: a SearchJob needs a valid (country, niche) pair and cities of that country.

    Called by search.service.create_job. Raises AppError (HTTP 400) with a machine-readable code:
      COUNTRY_NOT_SUPPORTED          unknown or disabled country
      NICHE_NOT_ALLOWED_FOR_COUNTRY  pair not in the (enabled) country_niches matrix
      NO_CITIES_SELECTED             no city_ids and all_cities is false
      CITY_NOT_IN_COUNTRY            some city id does not belong to the country (details lists them)

    When all_cities is true the returned city_ids is the full expanded list and any city_ids the client
    sent are ignored.
    """
    country = _normalize_code(country)
    niche = _normalize_code(niche)

    row = await repository.get_country(conn, country)
    if row is None or not row["enabled"]:
        raise AppError("COUNTRY_NOT_SUPPORTED", f"Country '{country}' is not supported", 400)

    if not await repository.niche_allowed_for_country(conn, country, niche):
        raise AppError(
            "NICHE_NOT_ALLOWED_FOR_COUNTRY",
            f"Niche '{niche}' is not allowed for country '{country}'",
            400,
        )

    if all_cities:
        expanded = await repository.all_city_ids(conn, country)
        if not expanded:
            raise AppError(
                "NO_CITIES_SELECTED",
                f"No cities are loaded for country '{country}'",
                400,
            )
        return ValidatedScope(country, niche, expanded, True)

    # de-duplicate, keep the user's order
    requested = list(dict.fromkeys(int(c) for c in (city_ids or [])))
    if not requested:
        raise AppError("NO_CITIES_SELECTED", "Select at least one city or use all_cities", 400)
    if len(requested) > MAX_CITY_IDS_PER_JOB:
        raise AppError("TOO_MANY_CITIES", f"At most {MAX_CITY_IDS_PER_JOB} cities per job", 400)

    found = await repository.find_city_ids_in_country(conn, country, requested)
    invalid = [c for c in requested if c not in found]
    if invalid:
        raise AppError(
            "CITY_NOT_IN_COUNTRY",
            f"{len(invalid)} city id(s) do not belong to country '{country}'",
            400,
            details={"city_ids": invalid[:50]},
        )
    return ValidatedScope(country, niche, requested, False)


async def get_cities(
    conn: asyncpg.Connection, city_ids: list[int], country: str | None = None
) -> list[dict]:
    """City details (name, admin1, lat, lng, population, ...) for the given ids.

    Used by discovery fan-out, which needs names and coordinates, not just ids. Ids that do not exist
    (or, when `country` is given, belong to another country) are simply absent from the result.
    """
    if not city_ids:
        return []
    rows = await repository.get_cities_by_ids(
        conn, list(dict.fromkeys(int(c) for c in city_ids)), _normalize_code(country) or None
    )
    return [
        {
            "id": r["geoname_id"],
            "name": r["name"],
            "ascii_name": r["ascii_name"],
            "admin1": r["admin1"],
            "admin1_code": r["admin1_code"],
            "country": r["country"],
            "lat": float(r["lat"]) if r["lat"] is not None else None,
            "lng": float(r["lng"]) if r["lng"] is not None else None,
            "population": r["population"],
            "timezone": r["timezone"],
        }
        for r in rows
    ]


async def get_city_districts(conn: asyncpg.Connection, city_ids: list[int]) -> dict[int, list[dict]]:
    """Curated districts per city (for discovery fan-out). Cities without districts are absent."""
    if not city_ids:
        return {}
    rows = await repository.list_districts(conn, city_ids, only_enabled=True)
    out: dict[int, list[dict]] = {}
    for r in rows:
        out.setdefault(r["city_geoname_id"], []).append(
            {
                "id": r["id"],
                "name": r["name"],
                "lat": float(r["lat"]) if r["lat"] is not None else None,
                "lng": float(r["lng"]) if r["lng"] is not None else None,
                "radius_km": float(r["radius_km"]) if r["radius_km"] is not None else None,
            }
        )
    return out
