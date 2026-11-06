"""Audit logging writer for admin and sensitive system events.

Writes immutable trail to audit_log table.
OWNER: Muhammad Ali (Database & Auth)
"""

from typing import Any
import asyncpg


async def write_audit(
    conn: asyncpg.Connection,
    actor_id: str | None,
    action: str,
    entity: str,
    entity_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Write an event record to the audit_log table."""
    await conn.execute(
        """
        insert into audit_log (actor_id, action, entity, entity_id, metadata)
        values ($1, $2, $3, $4, $5)
        """,
        actor_id,
        action,
        entity,
        entity_id,
        metadata,
    )
