"""Audit logging writer for admin and sensitive system events.

Writes immutable trail to audit_log table.
OWNER: Muhammad Ali (Database & Auth)
"""

import json
from typing import Any
import asyncpg


async def write_audit(
    conn: asyncpg.Connection,
    actor_id: str | None = None,
    action: str = "",
    entity: str | None = None,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    *,
    actor_user_id: str | None = None,
    entity_type: str | None = None,
) -> None:
    """Write an event record to the audit_log table."""
    resolved_actor = actor_user_id if actor_user_id is not None else actor_id
    resolved_entity = entity_type if entity_type is not None else entity
    await conn.execute(
        """
        insert into audit_log (actor_user_id, action, entity_type, entity_id, metadata)
        values ($1, $2, $3, $4, $5::jsonb)
        """,
        resolved_actor,
        action,
        resolved_entity,
        entity_id,
        json.dumps(metadata or {}, default=str),
    )
