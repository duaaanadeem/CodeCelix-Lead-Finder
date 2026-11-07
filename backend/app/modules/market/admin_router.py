"""PUT /v1/admin/country-niches (and curated city districts). OWNER: Omaima.

All routes need role 'admin'. Every change is written to audit_log.
"""

import asyncpg
from fastapi import APIRouter, Depends, Path

from app.core.deps import get_db, require_role
from app.core.errors import AppError, NotFoundError
from app.modules.market import repository
from app.modules.market.schemas import (
    CountryEnabledRequest,
    CountryNichesUpdateRequest,
    DistrictOut,
    DistrictsReplaceRequest,
)

admin_router = APIRouter(prefix="/v1/admin", tags=["Admin Market"])


@admin_router.get("/country-niches")
async def get_country_niches(
    _admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Full country x niche matrix including disabled rows."""
    rows = await repository.list_matrix(conn)
    return {"items": [dict(r) for r in rows]}


@admin_router.put("/country-niches")
async def update_country_niches(
    req: CountryNichesUpdateRequest,
    admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Add / enable / disable country-niche pairs. Unknown country or niche -> 400."""
    for item in req.items:
        if not await repository.country_exists(conn, item.country):
            raise AppError("UNKNOWN_COUNTRY", f"Country '{item.country}' does not exist", 400)
        if not await repository.niche_exists(conn, item.niche):
            raise AppError("UNKNOWN_NICHE", f"Niche '{item.niche}' does not exist", 400)

    async with conn.transaction():
        for item in req.items:
            await repository.upsert_country_niche(conn, item.country, item.niche, item.enabled)
        await repository.insert_audit(
            conn,
            actor_user_id=admin["id"],
            action="ADMIN_CONFIG_UPDATE",
            entity_type="country_niches",
            metadata={"items": [i.model_dump() for i in req.items]},
        )
    rows = await repository.list_matrix(conn)
    return {"status": "ok", "items": [dict(r) for r in rows]}


@admin_router.put("/countries/{cc}")
async def set_country_enabled(
    req: CountryEnabledRequest,
    cc: str = Path(min_length=2, max_length=2, pattern="^[A-Za-z]{2}$"),
    admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Rollout gate: enable a country for users after its golden-set check passes."""
    cc = cc.upper()
    async with conn.transaction():
        if not await repository.set_country_enabled(conn, cc, req.enabled):
            raise NotFoundError(f"Country '{cc}' does not exist", code="COUNTRY_NOT_FOUND")
        await repository.insert_audit(
            conn,
            actor_user_id=admin["id"],
            action="ADMIN_CONFIG_UPDATE",
            entity_type="countries",
            entity_id=cc,
            metadata={"enabled": req.enabled},
        )
    return {"status": "ok", "country": cc, "enabled": req.enabled}


@admin_router.get("/city-districts/{city_id}", response_model=list[DistrictOut])
async def get_city_districts(
    city_id: int,
    _admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    rows = await repository.list_districts(conn, [city_id], only_enabled=False)
    return [
        DistrictOut(
            id=r["id"],
            city_geoname_id=r["city_geoname_id"],
            name=r["name"],
            lat=float(r["lat"]) if r["lat"] is not None else None,
            lng=float(r["lng"]) if r["lng"] is not None else None,
            radius_km=float(r["radius_km"]) if r["radius_km"] is not None else None,
            sort_order=r["sort_order"],
            enabled=r["enabled"],
        )
        for r in rows
    ]


@admin_router.put("/city-districts/{city_id}")
async def replace_city_districts(
    city_id: int,
    req: DistrictsReplaceRequest,
    admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    """Replace the curated districts of one city (e.g. Dubai: Downtown, Marina, JVC, Business Bay)."""
    if not await repository.city_exists(conn, city_id):
        raise NotFoundError(f"City {city_id} does not exist", code="CITY_NOT_FOUND")

    names = [d.name.strip().lower() for d in req.districts]
    if len(names) != len(set(names)):
        raise AppError("DUPLICATE_DISTRICT", "District names must be unique within a city", 400)

    async with conn.transaction():
        await repository.replace_districts(conn, city_id, [d.model_dump() for d in req.districts])
        await repository.insert_audit(
            conn,
            actor_user_id=admin["id"],
            action="ADMIN_CONFIG_UPDATE",
            entity_type="city_districts",
            entity_id=str(city_id),
            metadata={"count": len(req.districts)},
        )
    return {"status": "ok", "city_id": city_id, "districts": len(req.districts)}
