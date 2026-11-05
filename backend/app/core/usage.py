"""Provider API usage and cost tracking.

Records requests and calculated cost to provider_usage table.
OWNER: Muhammad Ali (Database & Auth)
"""

from typing import Any
import asyncpg


async def record_usage(
    conn: asyncpg.Connection,
    job_id: str,
    provider: str,
    operation: str,
    units: int = 1,
    cost_usd: float = 0.0,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Record external API call usage and cost for budget capping and accounting."""
    await conn.execute(
        """
        insert into provider_usage (job_id, provider, operation, units, cost_usd, metadata)
        values ($1, $2, $3, $4, $5, $6)
        """,
        job_id,
        provider,
        operation,
        units,
        cost_usd,
        metadata,
    )
