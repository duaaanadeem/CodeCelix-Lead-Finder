"""Unit tests for the market module (no database needed). OWNER: Omaima."""

import pytest

from app.core.errors import AppError, NotFoundError
from app.modules.market import repository, service, validate_scope, expand_all_cities
from app.modules.market import geonames_loader as gl
from app.modules.market.repository import _escape_like

# Pretend DB: AE has cities 1 (Dubai) and 2 (Abu Dhabi); GB has city 3 (London). Only AE+REAL_ESTATE is allowed.
CITIES = {"AE": [1, 2], "GB": [3]}


@pytest.fixture
def fake_repo(monkeypatch):
    async def get_country(conn, code):
        if code == "XX":
            return {"code": "XX", "name": "Disabled", "calling_code": None, "enabled": False}
        if code in CITIES:
            return {"code": code, "name": code, "calling_code": None, "enabled": True}
        return None

    async def niche_allowed(conn, country, niche):
        return (country, niche) == ("AE", "REAL_ESTATE")

    async def find_city_ids(conn, country, city_ids):
        return {c for c in city_ids if c in CITIES.get(country, [])}

    async def all_city_ids(conn, country):
        return list(CITIES.get(country, []))

    monkeypatch.setattr(repository, "get_country", get_country)
    monkeypatch.setattr(repository, "niche_allowed_for_country", niche_allowed)
    monkeypatch.setattr(repository, "find_city_ids_in_country", find_city_ids)
    monkeypatch.setattr(repository, "all_city_ids", all_city_ids)


async def test_valid_scope(fake_repo):
    scope = await validate_scope(None, "ae", "real_estate", [1, 2, 1])   # lower-case + duplicate id
    assert scope.country == "AE" and scope.niche == "REAL_ESTATE"
    assert scope.city_ids == [1, 2] and scope.all_cities is False


async def test_unknown_or_disabled_country(fake_repo):
    for code in ("ZZ", "XX"):
        with pytest.raises(AppError) as e:
            await validate_scope(None, code, "REAL_ESTATE", [1])
        assert e.value.code == "COUNTRY_NOT_SUPPORTED" and e.value.status_code == 400


async def test_niche_not_allowed(fake_repo):
    with pytest.raises(AppError) as e:
        await validate_scope(None, "AE", "SAAS", [1])
    assert e.value.code == "NICHE_NOT_ALLOWED_FOR_COUNTRY"


async def test_city_not_in_country(fake_repo):
    with pytest.raises(AppError) as e:
        await validate_scope(None, "AE", "REAL_ESTATE", [1, 3])      # 3 is a GB city
    assert e.value.code == "CITY_NOT_IN_COUNTRY" and e.value.status_code == 400
    assert e.value.details == {"city_ids": [3]}


async def test_no_cities(fake_repo):
    with pytest.raises(AppError) as e:
        await validate_scope(None, "AE", "REAL_ESTATE", [])
    assert e.value.code == "NO_CITIES_SELECTED"


async def test_all_cities_expands_and_ignores_client_ids(fake_repo):
    scope = await validate_scope(None, "AE", "REAL_ESTATE", [3], all_cities=True)
    assert scope.city_ids == [1, 2] and scope.all_cities is True
    assert await expand_all_cities(None, "ae") == [1, 2]


async def test_expand_all_cities_unknown_country(fake_repo):
    with pytest.raises(NotFoundError):
        await expand_all_cities(None, "ZZ")


async def test_get_cities_returns_details_and_dedups_ids(monkeypatch):
    seen = {}

    async def fake(conn, ids, country):
        seen["args"] = (list(ids), country)
        return [{"geoname_id": 292223, "name": "Dubai", "ascii_name": "Dubai", "admin1": "Dubai",
                 "admin1_code": "03", "country": "AE", "lat": 25.07725, "lng": 55.30927,
                 "population": 1137347, "timezone": "Asia/Dubai"}]

    monkeypatch.setattr(repository, "get_cities_by_ids", fake)
    out = await service.get_cities(None, [292223, 292223], country="ae")
    assert seen["args"] == ([292223], "AE")
    assert out[0]["id"] == 292223 and out[0]["lat"] == 25.07725 and out[0]["admin1"] == "Dubai"
    assert await service.get_cities(None, []) == []


def test_like_escape():
    assert _escape_like("50%_off\\") == "50\\%\\_off\\\\"


# ---------------------------------------------------------------- GeoNames parsing

def test_parse_admin1_and_cities():
    admin1 = gl.parse_admin1(["AE.03\tDubai\tDubai\t292223\n", "garbage\n"])
    assert admin1 == {"AE.03": "Dubai"}

    dubai = "292223\tDubai\tDubai\tDubayy\t25.07725\t55.30927\tP\tPPLA\tAE\t\t03\t\t\t\t1137347\t\t5\tAsia/Dubai\t2024-01-01"
    london = "2643743\tLondon\tLondon\t\t51.5\t-0.12\tP\tPPLC\tGB\t\tENG\t\t\t\t8961989\t\t11\tEurope/London\t2024-01-01"
    rows = list(gl.parse_cities([dubai, london, "short\tline"], admin1, {"AE"}))
    assert rows == [(292223, "AE", "03", "Dubai", "Dubai", "Dubai", 25.07725, 55.30927, 1137347, "Asia/Dubai")]


def test_curated_districts_cover_gulf_major_cities():
    cities = {name for (_, name) in gl.CURATED_DISTRICTS}
    assert {"Dubai", "Abu Dhabi", "Riyadh", "Jeddah", "Doha", "Kuwait City", "Manama"} <= cities
