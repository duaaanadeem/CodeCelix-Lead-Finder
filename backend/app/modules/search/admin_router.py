
"""Admin cost dashboard endpoints.

OWNER: Mervat Gomaa.
"""

from datetime import datetime
from decimal import Decimal

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.deps import get_current_user, get_db


router = APIRouter(
    prefix="/v1/admin",
    tags=["Admin"],
)


def ensure_admin(current_user: dict) -> None:
    """Allow access only to administrator accounts."""

    role = str(current_user.get("role", "")).upper()

    if role not in {"ADMIN", "SUPER_ADMIN"}:
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )


@router.get("/costs")
async def get_cost_dashboard(
    start_date: datetime | None = Query(default=None),
    end_date: datetime | None = Query(default=None),
    conn: asyncpg.Connection = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    ensure_admin(current_user)

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="start_date must be before end_date",
        )

    totals = await conn.fetchrow(
        """
        SELECT
            COALESCE(SUM(cost_usd), 0) AS total_cost_usd,
            COALESCE(SUM(units), 0) AS total_units,
            COUNT(*) AS total_operations
        FROM provider_usage
        WHERE ($1::timestamptz IS NULL OR created_at >= $1)
          AND ($2::timestamptz IS NULL OR created_at <= $2)
        """,
        start_date,
        end_date,
    )

    providers = await conn.fetch(
        """
        SELECT
            provider,
            SUM(units)::bigint AS total_units,
            SUM(cost_usd) AS total_cost_usd,
            COUNT(*) AS operations
        FROM provider_usage
        WHERE ($1::timestamptz IS NULL OR created_at >= $1)
          AND ($2::timestamptz IS NULL OR created_at <= $2)
        GROUP BY provider
        ORDER BY SUM(cost_usd) DESC
        """,
        start_date,
        end_date,
    )

    daily_costs = await conn.fetch(
        """
        SELECT
            DATE(created_at) AS usage_date,
            SUM(cost_usd) AS cost_usd,
            SUM(units)::bigint AS units
        FROM provider_usage
        WHERE ($1::timestamptz IS NULL OR created_at >= $1)
          AND ($2::timestamptz IS NULL OR created_at <= $2)
        GROUP BY DATE(created_at)
        ORDER BY usage_date
        """,
        start_date,
        end_date,
    )

    return {
        "total_cost_usd": Decimal(totals["total_cost_usd"]),
        "total_units": totals["total_units"],
        "total_operations": totals["total_operations"],
        "providers": [dict(row) for row in providers],
        "daily_costs": [dict(row) for row in daily_costs],
    }
