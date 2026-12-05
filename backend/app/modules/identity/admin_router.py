"""FastAPI admin router for system limits and user quota administration.

Routes: /v1/admin/limits, /v1/admin/users
OWNER: Muhammad Ali (Database & Auth)
"""

import json
import asyncpg
from fastapi import APIRouter, Depends
from app.core.deps import get_db, require_role
from app.core.limits import get_app_limits, invalidate_limits_cache
from app.core.audit import write_audit
from app.modules.identity import repository
from app.modules.identity.schemas import (
    LimitUpdateRequest,
    UpdateUserCapRequest,
    UserResponse,
)

admin_router = APIRouter(prefix="/v1/admin", tags=["Admin Administration"])


@admin_router.get("/limits")
async def get_limits(
    _admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    return await get_app_limits(conn=conn)


@admin_router.put("/limits")
async def update_limits(
    req: LimitUpdateRequest,
    admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    for key, val in req.limits.items():
        try:
            parsed_val = json.loads(val) if isinstance(val, str) else val
        except (ValueError, TypeError):
            parsed_val = val

        await conn.execute(
            """
            insert into app_limits (key, value, updated_by)
            values ($1, $2::jsonb, $3)
            on conflict (key) do update
            set value = excluded.value,
                updated_by = excluded.updated_by,
                updated_at = now()
            """,
            key,
            json.dumps(parsed_val),
            admin["id"],
        )

    invalidate_limits_cache()
    await write_audit(
        conn=conn,
        actor_user_id=str(admin["id"]),
        action="UPDATE_APP_LIMITS",
        entity_type="app_limits",
        metadata={"updated_keys": list(req.limits.keys())},
    )
    return {"status": "ok", "limits": await get_app_limits(conn=conn)}


@admin_router.get("/users", response_model=list[UserResponse])
async def get_all_users(
    limit: int = 50,
    offset: int = 0,
    _admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    rows = await repository.list_users(conn, limit=limit, offset=offset)
    return [
        UserResponse(
            id=r["id"],
            email=r["email"],
            full_name=r["full_name"],
            role=r["role"],
            is_active=r["is_active"],
            email_verified=r["email_verified_at"] is not None,
            daily_lead_cap=r["daily_lead_cap"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


@admin_router.put("/users/{user_id}/cap")
async def set_user_daily_cap(
    user_id: str,
    req: UpdateUserCapRequest,
    admin: dict = Depends(require_role("admin")),
    conn: asyncpg.Connection = Depends(get_db),
):
    await repository.update_user_daily_cap(conn, user_id=user_id, daily_cap=req.daily_lead_cap)
    await write_audit(
        conn=conn,
        actor_user_id=str(admin["id"]),
        action="SET_USER_CAP",
        entity_type="users",
        entity_id=user_id,
        metadata={"daily_lead_cap": req.daily_lead_cap},
    )
    return {"status": "ok", "user_id": user_id, "daily_lead_cap": req.daily_lead_cap}
