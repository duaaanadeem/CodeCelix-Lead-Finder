"""User daily lead quota checking and reservation logic.

Leverages database view v_user_daily_usage.
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg
from app.core.errors import QuotaExceededError, UnauthorizedError
from app.core.limits import get_limit


async def check_user_quota(conn: asyncpg.Connection, user_id: str, requested_leads: int) -> int:
    """Check if the user has enough daily quota remaining.

    Returns remaining quota or raises QuotaExceededError.
    """
    user_cap = await conn.fetchval(
        "select daily_lead_cap from users where id = $1",
        user_id,
    )
    if user_cap is None:
        exists = await conn.fetchval("select exists(select 1 from users where id = $1)", user_id)
        if not exists:
            raise UnauthorizedError("User does not exist")

    if user_cap is not None:
        effective_cap = int(user_cap)
    else:
        default_cap = await get_limit("daily_lead_cap_per_user", default=None, conn=conn)
        if default_cap is None:
            default_cap = await get_limit("default_daily_lead_cap", default=500, conn=conn)
        effective_cap = int(default_cap)

    leads_used = await conn.fetchval(
        """
        select coalesce(leads_used, 0)
        from v_user_daily_usage
        where user_id = $1
          and usage_date = (now() at time zone 'UTC')::date
        """,
        user_id,
    )
    remaining = max(0, effective_cap - int(leads_used or 0))

    if remaining < requested_leads:
        raise QuotaExceededError(
            f"Requested {requested_leads} leads exceeds remaining daily quota of {remaining}"
        )

    return remaining
