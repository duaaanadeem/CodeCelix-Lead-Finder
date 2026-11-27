"""Seed script: loads GeoNames cities15000 + admin1 codes with CC-BY attribution. OWNER: Omaima.

GeoNames data is licensed CC BY 4.0: attribution is required (the API returns it in the
`attribution` field of the cities response; show it in the UI footer / docs).

Usage (run from backend/, after db/migrate.py has created the tables and seeded countries):

    # 1. download the files and load every seeded country (needs internet)
    python -m app.modules.market.geonames_loader --download

    # 2. or load from files you already downloaded
    python -m app.modules.market.geonames_loader \
        --cities path/to/cities15000.txt --admin1 path/to/admin1CodesASCII.txt

    # only some countries, and skip the curated Gulf districts
    python -m app.modules.market.geonames_loader --download --countries AE,SA --no-districts

Re-running is safe: cities are upserted by geoname_id, districts by (city, name).
"""

import argparse
import asyncio
import io
import sys
import zipfile
from pathlib import Path
from typing import Iterable, Iterator

CITIES_ZIP_URL = "https://download.geonames.org/export/dump/cities15000.zip"
ADMIN1_URL = "https://download.geonames.org/export/dump/admin1CodesASCII.txt"
ATTRIBUTION = "City data from GeoNames (https://www.geonames.org), licensed under CC BY 4.0."

# cities15000.txt columns (tab separated), see https://download.geonames.org/export/dump/readme.txt
COL_GEONAME_ID, COL_NAME, COL_ASCII, COL_LAT, COL_LNG = 0, 1, 2, 4, 5
COL_FEATURE_CLASS, COL_COUNTRY, COL_ADMIN1, COL_POPULATION, COL_TIMEZONE = 6, 8, 10, 14, 17
MIN_COLUMNS = 18

# Curated sub-areas for the major Gulf cities (spec section 6). Coordinates are approximate
# starting points for discovery fan-out; admins can change them via PUT /v1/admin/city-districts/{id}.
# (country, city name as in GeoNames) -> [(district, lat, lng, radius_km)]
CURATED_DISTRICTS: dict[tuple[str, str], list[tuple[str, float, float, float]]] = {
    ("AE", "Dubai"): [
        ("Downtown Dubai", 25.1972, 55.2744, 3.0),
        ("Dubai Marina", 25.0805, 55.1403, 3.0),
        ("Jumeirah Village Circle (JVC)", 25.0600, 55.2090, 3.0),
        ("Business Bay", 25.1850, 55.2650, 3.0),
        ("Deira", 25.2697, 55.3095, 4.0),
        ("Jumeirah", 25.2048, 55.2420, 5.0),
    ],
    ("AE", "Abu Dhabi"): [
        ("Al Reem Island", 24.4980, 54.4040, 3.0),
        ("Yas Island", 24.4672, 54.6031, 4.0),
        ("Khalidiyah", 24.4640, 54.3560, 3.0),
        ("Corniche", 24.4700, 54.3500, 3.0),
    ],
    ("SA", "Riyadh"): [
        ("Olaya", 24.6950, 46.6850, 4.0),
        ("Al Malqa", 24.8100, 46.6200, 4.0),
        ("King Abdullah Financial District", 24.7640, 46.6420, 3.0),
    ],
    ("SA", "Jeddah"): [
        ("Al Hamra", 21.5100, 39.1500, 4.0),
        ("Al Rawdah", 21.5600, 39.1600, 4.0),
    ],
    ("QA", "Doha"): [
        ("West Bay", 25.3230, 51.5280, 3.0),
        ("The Pearl", 25.3700, 51.5500, 3.0),
        ("Lusail", 25.4200, 51.5000, 5.0),
    ],
    ("KW", "Kuwait City"): [
        ("Salmiya", 29.3340, 48.0760, 4.0),
        ("Sharq", 29.3790, 47.9930, 3.0),
    ],
    ("BH", "Manama"): [
        ("Seef", 26.2370, 50.5310, 3.0),
        ("Juffair", 26.2150, 50.6040, 3.0),
    ],
}


# ------------------------------------------------------------------ pure parsing (no DB, no network)

def parse_admin1(lines: Iterable[str]) -> dict[str, str]:
    """admin1CodesASCII.txt -> {'AE.03': 'Dubai', 'US.CA': 'California', ...}.

    Line format: <country>.<admin1_code> TAB name TAB asciiname TAB geonameid
    """
    out: dict[str, str] = {}
    for line in lines:
        parts = line.rstrip("\n").split("\t")
        if len(parts) < 3 or "." not in parts[0]:
            continue
        # prefer the ASCII name (column 3) so UI grouping is consistent; fall back to name
        out[parts[0]] = parts[2] or parts[1]
    return out


def _to_float(value: str) -> float | None:
    try:
        return float(value)
    except ValueError:
        return None


def parse_cities(
    lines: Iterable[str], admin1_names: dict[str, str], countries: set[str]
) -> Iterator[tuple]:
    """cities15000.txt -> rows for the `cities` table, only for the wanted countries.

    Yields (geoname_id, country, admin1_code, admin1, name, ascii_name, lat, lng, population, timezone).
    Malformed lines and non-populated-place rows are skipped.
    """
    for line in lines:
        cols = line.rstrip("\n").split("\t")
        if len(cols) < MIN_COLUMNS:
            continue
        if cols[COL_FEATURE_CLASS] != "P":
            continue
        country = cols[COL_COUNTRY]
        if country not in countries:
            continue
        try:
            geoname_id = int(cols[COL_GEONAME_ID])
        except ValueError:
            continue
        admin1_code = cols[COL_ADMIN1] or None
        admin1 = admin1_names.get(f"{country}.{admin1_code}") if admin1_code else None
        population = int(cols[COL_POPULATION]) if cols[COL_POPULATION].isdigit() else None
        yield (
            geoname_id,
            country,
            admin1_code,
            admin1,
            cols[COL_NAME],
            cols[COL_ASCII] or None,
            _to_float(cols[COL_LAT]),
            _to_float(cols[COL_LNG]),
            population,
            cols[COL_TIMEZONE] or None,
        )


# ------------------------------------------------------------------ input files

def _read_text(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines(keepends=True)


def _read_cities_file(path: Path) -> list[str]:
    """Accept either cities15000.txt or the downloaded cities15000.zip."""
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as zf:
            with zf.open("cities15000.txt") as fh:
                return io.TextIOWrapper(fh, encoding="utf-8").readlines()
    return _read_text(path)


async def _download(dest_dir: Path) -> tuple[Path, Path]:
    import httpx  # already a project dependency

    dest_dir.mkdir(parents=True, exist_ok=True)
    cities_zip = dest_dir / "cities15000.zip"
    admin1_txt = dest_dir / "admin1CodesASCII.txt"
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        for url, target in ((CITIES_ZIP_URL, cities_zip), (ADMIN1_URL, admin1_txt)):
            print(f"Downloading {url} ...")
            resp = await client.get(url)
            resp.raise_for_status()
            target.write_bytes(resp.content)
    return cities_zip, admin1_txt


# ------------------------------------------------------------------ database

UPSERT_CITY_SQL = """
insert into cities (geoname_id, country, admin1_code, admin1, name, ascii_name, lat, lng, population, timezone)
values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
on conflict (geoname_id) do update set
  country = excluded.country, admin1_code = excluded.admin1_code, admin1 = excluded.admin1,
  name = excluded.name, ascii_name = excluded.ascii_name, lat = excluded.lat, lng = excluded.lng,
  population = excluded.population, timezone = excluded.timezone
"""


async def load_cities(conn, rows: list[tuple]) -> int:
    async with conn.transaction():
        await conn.executemany(UPSERT_CITY_SQL, rows)
    return len(rows)


async def seed_curated_districts(conn) -> tuple[int, list[str]]:
    """Insert CURATED_DISTRICTS for cities that exist. Returns (inserted_or_updated, missing_cities)."""
    done, missing = 0, []
    async with conn.transaction():
        for (country, city_name), districts in CURATED_DISTRICTS.items():
            city_id = await conn.fetchval(
                """
                select geoname_id from cities
                where country = $1 and (name = $2 or ascii_name = $2)
                order by population desc nulls last limit 1
                """,
                country,
                city_name,
            )
            if city_id is None:
                missing.append(f"{city_name} ({country})")
                continue
            for order, (name, lat, lng, radius) in enumerate(districts):
                await conn.execute(
                    """
                    insert into city_districts (city_geoname_id, name, lat, lng, radius_km, sort_order)
                    values ($1, $2, $3, $4, $5, $6)
                    on conflict (city_geoname_id, name) do update set
                      lat = excluded.lat, lng = excluded.lng, radius_km = excluded.radius_km,
                      sort_order = excluded.sort_order
                    """,
                    city_id, name, lat, lng, radius, order,
                )
                done += 1
    return done, missing


async def run(args: argparse.Namespace) -> int:
    import asyncpg
    from app.core.config import settings

    if args.download:
        cities_path, admin1_path = await _download(Path(args.cache_dir))
    elif args.cities and args.admin1:
        cities_path, admin1_path = Path(args.cities), Path(args.admin1)
    else:
        print("Give --download, or both --cities and --admin1.", file=sys.stderr)
        return 2

    conn = await asyncpg.connect(settings.DATABASE_URL)
    try:
        known = {r["code"] for r in await conn.fetch("select code from countries")}
        wanted = {c.strip().upper() for c in args.countries.split(",")} if args.countries else known
        unknown = wanted - known
        if unknown:
            print(f"Not in the countries table (run db/migrate.py first?): {sorted(unknown)}", file=sys.stderr)
            return 2

        admin1_names = parse_admin1(_read_text(admin1_path))
        rows = list(parse_cities(_read_cities_file(cities_path), admin1_names, wanted))
        if not rows:
            print("No matching cities found in the file.", file=sys.stderr)
            return 1

        n = await load_cities(conn, rows)
        per_country: dict[str, int] = {}
        for r in rows:
            per_country[r[1]] = per_country.get(r[1], 0) + 1
        print(f"Loaded {n} cities: " + ", ".join(f"{c}={k}" for c, k in sorted(per_country.items())))

        if not args.no_districts:
            done, missing = await seed_curated_districts(conn)
            print(f"Curated districts upserted: {done}")
            if missing:
                print(f"  (cities not found, districts skipped: {', '.join(missing)})")

        print(ATTRIBUTION)
        return 0
    finally:
        await conn.close()


def main() -> None:
    p = argparse.ArgumentParser(description="Load GeoNames cities15000 into the cities table.")
    p.add_argument("--download", action="store_true", help="download cities15000.zip and admin1CodesASCII.txt")
    p.add_argument("--cache-dir", default=".geonames_cache", help="where --download saves the files")
    p.add_argument("--cities", help="path to cities15000.txt (or .zip)")
    p.add_argument("--admin1", help="path to admin1CodesASCII.txt")
    p.add_argument("--countries", help="comma list of ISO-2 codes (default: every row in countries)")
    p.add_argument("--no-districts", action="store_true", help="skip the curated Gulf districts")
    sys.exit(asyncio.run(run(p.parse_args())))


if __name__ == "__main__":
    main()
