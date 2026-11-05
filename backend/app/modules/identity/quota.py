"""User daily lead quota checking and reservation logic.

Leverages database view v_user_daily_usage.
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg
from app.core.errors import QuotaExceededError
from app.core.limits import get_limit


async def check_user_quota(conn: asyncpg.Connection, user_id: str, requested_leads: int) -> int:
    """Check if the user has enough daily quota remaining.
    
    Returns remaining quota or raises QuotaExceededError.
    """
    row = await conn.fetchrow(
        """
        select remaining_leads, effective_cap, total_usage
        from v_user_daily_usage
        where user_id = $1
        """,
        user_id,
    )

    if row is not None:
        remaining = row["remaining_leads"]
    else:
        # User has no jobs today: check their cap vs default
        user_cap = await conn.fetchval(
            "select daily_lead_cap from users where id = $1", user_id
        )
        default_cap = await get_limit("default_daily_lead_cap", default=500, conn=conn)
        remaining = user_cap if user_cap is not None else default_cap

    if remaining < requested_leads:
        raise QuotaExceededError(
            f"Requested {requested_leads} leads exceeds remaining daily quota of {remaining}"
        )

    return remaining
