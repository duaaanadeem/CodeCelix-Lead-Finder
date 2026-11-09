"""Tests for the Market public-contract adapter. OWNER: Huzaifa."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.modules.discovery import market
from app.modules.discovery.fanout import CityRecord, DistrictRecord


def test_city_from_market_normalizes_decimal_and_optional_fields() -> None:
    city = market.city_from_market(
        {
            "id": 292223,
            "name": "Dubai",
            "country": "ae",
            "lat": Decimal("25.080500"),
            "lng": Decimal("55.140300"),
            "population": None,
        }
    )

    assert city == CityRecord(292223, "AE", "Dubai", 25.0805, 55.1403, 0)


def test_district_from_market_preserves_market_order() -> None:
    district = market.district_from_market(
        292223,
        {
            "name": "JVC",
            "lat": 25.06,
            "lng": 55.2,
            "radius_km": Decimal("3.50"),
        },
        sort_order=4,
    )

    assert district == DistrictRecord(
        292223,
        "JVC",
        25.06,
        55.2,
        3.5,
        sort_order=4,
    )


def test_market_rows_missing_required_fields_raise() -> None:
    with pytest.raises(market.MarketInputError):
        market.city_from_market({"name": "Dubai", "country": "AE"})
    with pytest.raises(market.MarketInputError):
        market.district_from_market(1, {"lat": 25.0, "lng": 55.0})


@pytest.mark.asyncio
async def test_load_market_inputs_preserves_request_order_and_missing_ids(
    monkeypatch,
) -> None:
    calls: list[tuple] = []

    async def fake_get_cities(conn, city_ids, country=None):
        calls.append(("cities", city_ids, country))
        return [
            {"id": 2, "name": "Abu Dhabi", "country": "AE", "lat": 24.4, "lng": 54.3},
            {"id": 1, "name": "Dubai", "country": "AE", "lat": 25.0, "lng": 55.0},
        ]

    async def fake_get_districts(conn, city_ids):
        calls.append(("districts", city_ids))
        return {
            1: [
                {"name": "Marina", "lat": 25.08, "lng": 55.14, "radius_km": 3.0},
                {"name": "JVC", "lat": 25.06, "lng": 55.2, "radius_km": 4.0},
            ]
        }

    monkeypatch.setattr(market, "get_cities", fake_get_cities)
    monkeypatch.setattr(market, "get_city_districts", fake_get_districts)

    snapshot = await market.load_market_inputs(
        None,
        [1, 2, 3],
        country="AE",
    )

    assert [city.geoname_id for city in snapshot.cities] == [1, 2]
    assert snapshot.missing_city_ids == (3,)
    assert calls == [
        ("cities", [1, 2, 3], "AE"),
        ("districts", [1, 2]),
    ]
    assert [district.name for district in snapshot.districts] == ["Marina", "JVC"]
    assert list(snapshot.districts_by_city) == [1]
