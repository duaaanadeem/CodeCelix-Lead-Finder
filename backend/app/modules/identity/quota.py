"""User daily lead quota checking and reservation logic.

Leverages database view v_user_daily_usage.
OWNER: Muhammad Ali (Database & Auth)
"""

import asyncpg
from app.core.errors import QuotaExceededError, UnauthorizedError
from app.core.limits import get_limit


async def get_effective_daily_cap(conn: asyncpg.Connection, user_id: str) -> int | None:
    """Return effective daily lead limit for a user, or None when unlimited (admin)."""
    row = await conn.fetchrow(
        "select role, daily_lead_cap from users where id = $1",
        user_id,
    )
    if row is None:
        raise UnauthorizedError("User does not exist")

    if row["role"] == "admin":
        return None

    if row["daily_lead_cap"] is not None:
        return int(row["daily_lead_cap"])

    default_cap = await get_limit("daily_lead_cap_per_user", default=None, conn=conn)
    if default_cap is None:
        default_cap = await get_limit("default_daily_lead_cap", default=500, conn=conn)
    return int(default_cap)


async def is_user_daily_cap_reached(conn: asyncpg.Connection, user_id: str) -> bool:
    """Return True when a non-admin user has reached or exceeded their daily accepted lead cap."""
    effective_cap = await get_effective_daily_cap(conn, user_id)
    if effective_cap is None:
        return False

    accepted_today = await conn.fetchval(
        """
        select coalesce(sum(accepted_count), 0)
        from search_jobs
        where user_id = $1
          and status <> 'FAILED'
          and (created_at at time zone 'UTC')::date = (now() at time zone 'UTC')::date
        """,
        user_id,
    )
    return int(accepted_today or 0) >= effective_cap


async def check_user_quota(conn: asyncpg.Connection, user_id: str, requested_leads: int) -> int:
    """Check if the user has enough daily quota remaining.

    Returns remaining quota or raises QuotaExceededError. Admins are unlimited.
    """
    effective_cap = await get_effective_daily_cap(conn, user_id)
    if effective_cap is None:
        return 1_000_000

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
