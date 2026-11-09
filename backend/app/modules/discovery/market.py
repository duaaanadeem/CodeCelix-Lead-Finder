"""Adapters from the public Market API to pure discovery fan-out records.

The discovery module intentionally consumes Market through its public
``get_cities`` / ``get_city_districts`` contract only. Decimal and nullable
database values are normalized here so the pure fan-out layer receives stable
dataclasses.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.modules.market import get_cities, get_city_districts

from .fanout import CityRecord, DistrictRecord

if TYPE_CHECKING:
    import asyncpg


class MarketInputError(ValueError):
    """Raised when Market returns an unusable city or district row."""


@dataclass(frozen=True)
class MarketSnapshot:
    """Market city/district data converted for discovery planning."""

    cities: tuple[CityRecord, ...]
    districts: tuple[DistrictRecord, ...]
    missing_city_ids: tuple[int, ...] = ()

    @property
    def city_ids(self) -> tuple[int, ...]:
        return tuple(city.geoname_id for city in self.cities)

    @property
    def districts_by_city(self) -> dict[int, tuple[DistrictRecord, ...]]:
        grouped: dict[int, list[DistrictRecord]] = {}
        for district in self.districts:
            grouped.setdefault(district.city_geoname_id, []).append(district)
        return {city_id: tuple(items) for city_id, items in grouped.items()}


def _required_text(row: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    raise MarketInputError(f"Market row is missing required field {keys[0]!r}")


def _optional_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def city_from_market(row: Mapping[str, Any]) -> CityRecord:
    """Convert one public Market city dict to :class:`CityRecord`."""

    raw_id = row.get("id", row.get("geoname_id"))
    if raw_id is None:
        raise MarketInputError("Market city row is missing 'id'")

    population = row.get("population")
    return CityRecord(
        geoname_id=int(raw_id),
        country=_required_text(row, "country"),
        name=_required_text(row, "name", "ascii_name"),
        lat=_optional_float(row.get("lat")),
        lng=_optional_float(row.get("lng")),
        population=0 if population is None else int(population),
    )


def district_from_market(
    city_geoname_id: int,
    row: Mapping[str, Any],
    *,
    sort_order: int = 0,
) -> DistrictRecord:
    """Convert one public Market district dict to :class:`DistrictRecord`."""

    return DistrictRecord(
        city_geoname_id=int(city_geoname_id),
        name=_required_text(row, "name"),
        lat=_optional_float(row.get("lat")),
        lng=_optional_float(row.get("lng")),
        radius_km=_optional_float(row.get("radius_km")),
        enabled=True,
        sort_order=int(row.get("sort_order", sort_order)),
    )


async def load_market_inputs(
    conn: asyncpg.Connection,
    city_ids: Sequence[int],
    *,
    country: str | None = None,
) -> MarketSnapshot:
    """Load Market city and district records for discovery fan-out.

    Request order is preserved for cities. Districts keep the order returned by
    Market, which is already curated by Omaima's repository query.
    """

    requested = tuple(dict.fromkeys(int(city_id) for city_id in city_ids))
    if not requested:
        return MarketSnapshot(cities=(), districts=())

    rows = await get_cities(conn, list(requested), country=country)
    cities_by_id = {city.geoname_id: city for city in map(city_from_market, rows)}
    cities = tuple(
        cities_by_id[city_id] for city_id in requested if city_id in cities_by_id
    )
    missing = tuple(city_id for city_id in requested if city_id not in cities_by_id)

    district_rows = await get_city_districts(
        conn, [city.geoname_id for city in cities]
    )
    districts: list[DistrictRecord] = []
    for city_id, items in district_rows.items():
        normalized_city_id = int(city_id)
        for sort_order, row in enumerate(items):
            districts.append(
                district_from_market(
                    normalized_city_id,
                    row,
                    sort_order=sort_order,
                )
            )

    return MarketSnapshot(
        cities=cities,
        districts=tuple(districts),
        missing_city_ids=missing,
    )
