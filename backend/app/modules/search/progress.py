
import json
from typing import Any
from uuid import UUID

import asyncpg


async def save_job_event(
    conn: asyncpg.Connection,
    job_id: UUID,
    event_type: str,
    payload: dict[str, Any],
) -> int:
    """Save a search job event in the database."""

    event = await conn.fetchrow(
        """
        INSERT INTO job_events (job_id, type, payload)
        VALUES ($1, $2, $3::jsonb)
        RETURNING id
        """,
        job_id,
        event_type,
        json.dumps(payload, default=str),
    )

    return event["id"]


async def get_job_events(
    conn: asyncpg.Connection,
    job_id: UUID,
    last_event_id: int = 0,
    limit: int = 100,
) -> list[asyncpg.Record]:
    """Return events after the last received event ID."""

    return await conn.fetch(
        """
        SELECT id, type, payload, created_at
        FROM job_events
        WHERE job_id = $1
          AND id > $2
        ORDER BY id ASC
        LIMIT $3
        """,
        job_id,
        last_event_id,
        limit,
    )
