"""Periodic cleanup job for expired refresh tokens and user action tokens.

OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg


async def purge_expired_tokens(conn: asyncpg.Connection) -> int:
    """Delete expired or ancient revoked tokens from database to conserve storage."""
    result = await conn.execute(
        """
        delete from refresh_tokens
        where expires_at < now() - interval '30 days'
           or (revoked_at is not null and revoked_at < now() - interval '30 days')
        """
    )
    # Parse deleted rows count
    count = int(result.split(" ")[-1]) if "DELETE" in result else 0
    return count
