
import asyncpg


RETENTION_MONTHS = 12


async def cleanup_expired_leads(
    conn: asyncpg.Connection,
) -> int:
    async with conn.transaction():
        result = await conn.execute(
            """
            DELETE FROM leads
            WHERE created_at < NOW() - INTERVAL '12 months'
            """
        )

    # asyncpg returns a command status such as "DELETE 15".
    return int(result.split()[-1])


async def run_retention_cleanup(
    pool: asyncpg.Pool,
) -> int:
    async with pool.acquire() as conn:
        return await cleanup_expired_leads(conn)
