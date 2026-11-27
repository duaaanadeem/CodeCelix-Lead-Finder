"""Table-driven matrix test: 7 countries x 4 niches = 28 combinations. Only allowed combinations pass. OWNER: Omaima + Duaa.

Two layers:
  1. test_validate_scope_matrix      - no database; validate_scope() against the spec matrix (section 1)
  2. test_database_matrix_matches_spec - needs the seeded DB; skipped automatically if it is unreachable
"""

import pytest

from app.core.errors import AppError
from app.modules.market import repository, validate_scope

COUNTRIES = ["AE", "SA", "QA", "KW", "BH", "GB", "US"]
NICHES = ["REAL_ESTATE", "CLINICS", "B2B_AGENCIES", "SAAS"]

# Spec section 1: the 17 allowed combinations.
ALLOWED = (
    {(c, n) for c in ("AE", "SA", "QA", "KW", "BH") for n in ("REAL_ESTATE", "CLINICS")}
    | {("GB", n) for n in ("CLINICS", "B2B_AGENCIES", "SAAS")}
    | {("US", n) for n in NICHES}
)
CITY_ID = {c: 1000 + i for i, c in enumerate(COUNTRIES)}   # one fake city per country

COMBOS = [(c, n) for c in COUNTRIES for n in NICHES]


def test_spec_has_28_combos_and_17_allowed():
    assert len(COMBOS) == 28
    assert len(ALLOWED) == 17


@pytest.fixture
def fake_repo(monkeypatch):
    async def get_country(conn, code):
        return {"code": code, "name": code, "calling_code": None, "enabled": True} if code in COUNTRIES else None

    async def niche_allowed(conn, country, niche):
        return (country, niche) in ALLOWED

    async def find_city_ids(conn, country, city_ids):
        return {c for c in city_ids if CITY_ID.get(country) == c}

    async def all_city_ids(conn, country):
        return [CITY_ID[country]]

    monkeypatch.setattr(repository, "get_country", get_country)
    monkeypatch.setattr(repository, "niche_allowed_for_country", niche_allowed)
    monkeypatch.setattr(repository, "find_city_ids_in_country", find_city_ids)
    monkeypatch.setattr(repository, "all_city_ids", all_city_ids)


@pytest.mark.parametrize("country,niche", COMBOS)
async def test_validate_scope_matrix(fake_repo, country, niche):
    if (country, niche) in ALLOWED:
        scope = await validate_scope(None, country, niche, [CITY_ID[country]])
        assert (scope.country, scope.niche, scope.city_ids) == (country, niche, [CITY_ID[country]])
    else:
        with pytest.raises(AppError) as exc:
            await validate_scope(None, country, niche, [CITY_ID[country]])
        assert exc.value.code == "NICHE_NOT_ALLOWED_FOR_COUNTRY"
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_database_matrix_matches_spec():
    """The seeded country_niches table must contain exactly the 17 spec combos, all enabled."""
    import asyncpg
    from app.core.config import settings

    try:
        conn = await asyncpg.connect(settings.DATABASE_URL, timeout=3)
    except Exception:
        pytest.skip("database not reachable")
    try:
        rows = await conn.fetch("select country, niche from country_niches where enabled")
        assert {(r["country"], r["niche"]) for r in rows} == ALLOWED
        for country, niche in COMBOS:
            assert await repository.niche_allowed_for_country(conn, country, niche) == ((country, niche) in ALLOWED)
    finally:
        await conn.close()
