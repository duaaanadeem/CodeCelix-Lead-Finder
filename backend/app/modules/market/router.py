"""GET /v1/markets, GET /v1/markets/{cc}/cities?q=&admin1=&limit=. OWNER: Omaima.

Auth: any logged-in user (Bearer token or httpOnly cookie, via get_current_user).
"""

import asyncpg
from fastapi import APIRouter, Depends, Path, Query

from app.core.deps import get_current_user, get_db
from app.modules.market import service
from app.modules.market.schemas import CitiesResponse, MarketOut, RegionsResponse

router = APIRouter(prefix="/v1/markets", tags=["Markets"])

CountryPath = Path(min_length=2, max_length=2, pattern="^[A-Za-z]{2}$", description="ISO-2 country code")


@router.get("", response_model=list[MarketOut])
async def get_markets(
    _user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Countries and their allowed niches (drives the Country and Niche dropdowns)."""
    return await service.list_markets(conn)


@router.get("/{cc}/cities", response_model=CitiesResponse)
async def get_cities(
    cc: str = CountryPath,
    q: str | None = Query(default=None, max_length=100, description="Name search (prefix first, then contains)"),
    admin1: str | None = Query(default=None, max_length=100, description="Emirate/state/region code or name"),
    limit: int = Query(default=service.DEFAULT_CITY_LIMIT, ge=1, le=service.MAX_CITY_LIMIT),
    _user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_db),
):
    """City autocomplete for one country. `total` is the number of matches before `limit`."""
    return await service.search_cities(conn, cc, q=q, admin1=admin1, limit=limit)


@router.get("/{cc}/regions", response_model=RegionsResponse)
async def get_regions(
    cc: str = CountryPath,
    _user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Emirates / states / regions of a country with city counts (for the grouping + USA state filter)."""
    return await service.list_regions(conn, cc)
