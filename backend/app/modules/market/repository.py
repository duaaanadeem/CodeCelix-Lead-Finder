"""Database queries for countries, niches, country_niches, cities, city_districts. OWNER: Omaima.

Pure SQL, no business rules. Every function takes an asyncpg connection.
"""

import json
from typing import Any, Sequence

import asyncpg


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input like '50%' is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# ------------------------------------------------------------ markets

async def list_markets(conn: asyncpg.Connection) -> list[dict[str, Any]]:
    """Enabled countries with their enabled niches (only enabled matrix rows)."""
    rows = await conn.fetch(
        """
        select c.code, c.name, c.calling_code,
               coalesce(
                 array_agg(cn.niche order by cn.niche) filter (where cn.niche is not null),
                 '{}'
               ) as niches
        from countries c
        left join country_niches cn
               on cn.country = c.code and cn.enabled
        left join niches n
               on n.code = cn.niche and n.enabled
        where c.enabled
          and (cn.niche is null or n.code is not null)
        group by c.code, c.name, c.calling_code, c.sort_order
        order by c.sort_order, c.name
        """
    )
    return [dict(r) for r in rows]


async def get_country(conn: asyncpg.Connection, code: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        "select code, name, calling_code, enabled from countries where code = $1", code
    )


async def niche_allowed_for_country(conn: asyncpg.Connection, country: str, niche: str) -> bool:
    """True only if the matrix row exists AND country, niche and the row are all enabled."""
    return bool(
        await conn.fetchval(
            """
            select exists (
              select 1
              from country_niches cn
              join countries c on c.code = cn.country and c.enabled
              join niches    n on n.code = cn.niche   and n.enabled
              where cn.country = $1 and cn.niche = $2 and cn.enabled
            )
            """,
            country,
            niche,
        )
    )


async def niche_exists(conn: asyncpg.Connection, niche: str) -> bool:
    return bool(await conn.fetchval("select exists (select 1 from niches where code = $1)", niche))


# ------------------------------------------------------------ cities

async def search_cities(
    conn: asyncpg.Connection,
    country: str,
    q: str | None = None,
    admin1: str | None = None,
    limit: int = 200,
) -> tuple[list[asyncpg.Record], int]:
    """City autocomplete. Returns (rows, total_matches).

    - q: prefix matches rank first, then 'contains' matches; also matches ascii_name
    - admin1: matches admin1_code or admin1 name (case-insensitive)
    - order: prefix-first, then biggest population, then name
    """
    where = ["country = $1"]
    args: list[Any] = [country]

    if admin1:
        args.append(admin1.strip())
        where.append(f"(admin1_code = ${len(args)} or lower(admin1) = lower(${len(args)}))")

    order_prefix: str | None = None
    if q and q.strip():
        term = _escape_like(q.strip().lower())
        args.append(term + "%")
        prefix_idx = len(args)
        args.append("%" + term + "%")
        contains_idx = len(args)
        where.append(
            f"(lower(name) like ${prefix_idx} escape '\\' "
            f"or lower(ascii_name) like ${prefix_idx} escape '\\' "
            f"or lower(name) like ${contains_idx} escape '\\' "
            f"or lower(ascii_name) like ${contains_idx} escape '\\')"
        )
        order_prefix = (
            f"case when lower(name) like ${prefix_idx} escape '\\' "
            f"or lower(ascii_name) like ${prefix_idx} escape '\\' then 0 else 1 end"
        )

    where_sql = " and ".join(where)
    total = await conn.fetchval(f"select count(*) from cities where {where_sql}", *args)

    order_sql = (
        f"{order_prefix}, population desc nulls last, name"
        if order_prefix
        else "population desc nulls last, name"
    )
    args.append(limit)
    rows = await conn.fetch(
        f"""
        select geoname_id, country, admin1_code, admin1, name, lat, lng, population
        from cities
        where {where_sql}
        order by {order_sql}
        limit ${len(args)}
        """,
        *args,
    )
    return rows, int(total or 0)


async def get_cities_by_ids(
    conn: asyncpg.Connection, city_ids: Sequence[int], country: str | None = None
) -> list[asyncpg.Record]:
    """Full rows for the given GeoNames ids (optionally restricted to one country)."""
    return await conn.fetch(
        """
        select geoname_id, country, admin1_code, admin1, name, ascii_name, lat, lng, population, timezone
        from cities
        where geoname_id = any($1::bigint[]) and ($2::text is null or country = $2)
        order by population desc nulls last, name
        """,
        list(city_ids),
        country,
    )


async def list_regions(conn: asyncpg.Connection, country: str) -> list[asyncpg.Record]:
    """Distinct admin1 regions (emirates / states / regions) with city counts."""
    return await conn.fetch(
        """
        select admin1_code as code, coalesce(admin1, admin1_code, 'Other') as name, count(*)::int as city_count
        from cities
        where country = $1
        group by admin1_code, admin1
        order by name
        """,
        country,
    )


async def count_cities_in_country(conn: asyncpg.Connection, country: str) -> int:
    return int(await conn.fetchval("select count(*) from cities where country = $1", country) or 0)


async def find_city_ids_in_country(
    conn: asyncpg.Connection, country: str, city_ids: Sequence[int]
) -> set[int]:
    """Which of `city_ids` actually belong to `country`."""
    rows = await conn.fetch(
        "select geoname_id from cities where country = $1 and geoname_id = any($2::bigint[])",
        country,
        list(city_ids),
    )
    return {r["geoname_id"] for r in rows}


async def all_city_ids(conn: asyncpg.Connection, country: str) -> list[int]:
    rows = await conn.fetch(
        "select geoname_id from cities where country = $1 order by population desc nulls last, geoname_id",
        country,
    )
    return [r["geoname_id"] for r in rows]


# ------------------------------------------------------------ districts

async def list_districts(
    conn: asyncpg.Connection, city_geoname_ids: Sequence[int], only_enabled: bool = True
) -> list[asyncpg.Record]:
    return await conn.fetch(
        f"""
        select id, city_geoname_id, name, lat, lng, radius_km, sort_order, enabled
        from city_districts
        where city_geoname_id = any($1::bigint[]) {"and enabled" if only_enabled else ""}
        order by city_geoname_id, sort_order, name
        """,
        list(city_geoname_ids),
    )


async def city_exists(conn: asyncpg.Connection, geoname_id: int) -> bool:
    return bool(await conn.fetchval("select exists (select 1 from cities where geoname_id = $1)", geoname_id))


async def replace_districts(
    conn: asyncpg.Connection, city_geoname_id: int, districts: Sequence[dict[str, Any]]
) -> None:
    """Replace a city's curated districts. Caller wraps this in a transaction."""
    await conn.execute("delete from city_districts where city_geoname_id = $1", city_geoname_id)
    if districts:
        await conn.executemany(
            """
            insert into city_districts (city_geoname_id, name, lat, lng, radius_km, sort_order, enabled)
            values ($1, $2, $3, $4, $5, $6, $7)
            """,
            [
                (city_geoname_id, d["name"], d.get("lat"), d.get("lng"), d.get("radius_km"),
                 d.get("sort_order", 0), d.get("enabled", True))
                for d in districts
            ],
        )


# ------------------------------------------------------------ admin: matrix

async def list_matrix(conn: asyncpg.Connection) -> list[asyncpg.Record]:
    """Full matrix including disabled rows (admin view)."""
    return await conn.fetch(
        "select country, niche, enabled from country_niches order by country, niche"
    )


async def country_exists(conn: asyncpg.Connection, code: str) -> bool:
    return bool(await conn.fetchval("select exists (select 1 from countries where code = $1)", code))


async def upsert_country_niche(conn: asyncpg.Connection, country: str, niche: str, enabled: bool) -> None:
    await conn.execute(
        """
        insert into country_niches (country, niche, enabled) values ($1, $2, $3)
        on conflict (country, niche) do update set enabled = excluded.enabled
        """,
        country,
        niche,
        enabled,
    )


async def set_country_enabled(conn: asyncpg.Connection, code: str, enabled: bool) -> bool:
    result = await conn.execute("update countries set enabled = $2 where code = $1", code, enabled)
    return result.endswith(" 1")


# ------------------------------------------------------------ audit

async def insert_audit(
    conn: asyncpg.Connection,
    actor_user_id: Any,
    action: str,
    entity_type: str,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Write to audit_log using the real column names from 001_init_schema.sql.

    NOTE: app/core/audit.py:write_audit currently uses columns (actor_id, entity) that do not
    exist in audit_log (actual: actor_user_id, entity_type) and passes a dict to a jsonb column.
    Until Ali fixes it, the market module writes its audit rows here.
    """
    await conn.execute(
        """
        insert into audit_log (actor_user_id, action, entity_type, entity_id, metadata)
        values ($1, $2, $3, $4, $5::jsonb)
        """,
        actor_user_id,
        action,
        entity_type,
        entity_id,
        json.dumps(metadata or {}),
    )
