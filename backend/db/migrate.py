"""Database migration and seed runner.

Tracks applied migrations in schema_migrations table.
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncio
import os
import sys
from pathlib import Path
import asyncpg

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
SEEDS_DIR = Path(__file__).parent / "seeds"


async def get_connection_url() -> str:
    from app.core.config import settings
    return settings.DATABASE_URL


async def run_migrations(dsn: str | None = None, include_seeds: bool = True):
    if dsn is None:
        # Fallback to env variable if config is not imported yet
        dsn = os.getenv(
            "DATABASE_URL",
            "postgresql://postgres:password123@localhost:5432/leadfinder",
        )

    conn = await asyncpg.connect(dsn)
    try:
        # Ensure schema_migrations table exists
        await conn.execute("""
            create table if not exists schema_migrations (
                version text primary key,
                applied_at timestamptz not null default now()
            );
        """)

        # 1. Apply migrations in order
        if MIGRATIONS_DIR.exists():
            migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
            for sql_file in migration_files:
                version = sql_file.name
                already_applied = await conn.fetchval(
                    "select exists(select 1 from schema_migrations where version = $1)",
                    version,
                )
                if not already_applied:
                    print(f"Applying migration: {version}...")
                    sql = sql_file.read_text(encoding="utf-8")
                    await conn.execute(sql)
                    await conn.execute(
                        "insert into schema_migrations (version) values ($1)",
                        version,
                    )
                    print(f"Applied migration: {version}")
                else:
                    print(f"Migration {version} already applied.")

        # 2. Apply seeds if requested
        if include_seeds and SEEDS_DIR.exists():
            seed_files = sorted(SEEDS_DIR.glob("*.sql"))
            for seed_file in seed_files:
                version = seed_file.name
                already_applied = await conn.fetchval(
                    "select exists(select 1 from schema_migrations where version = $1)",
                    version,
                )
                if not already_applied:
                    print(f"Applying seed: {version}...")
                    sql = seed_file.read_text(encoding="utf-8")
                    await conn.execute(sql)
                    await conn.execute(
                        "insert into schema_migrations (version) values ($1)",
                        version,
                    )
                    print(f"Applied seed: {version}")
                else:
                    print(f"Seed {version} already applied.")

    finally:
        await conn.close()


if __name__ == "__main__":
    include_seeds = "--no-seeds" not in sys.argv
    asyncio.run(run_migrations(include_seeds=include_seeds))
