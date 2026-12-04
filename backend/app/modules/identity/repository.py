"""Database queries for users, auth identities, and refresh tokens.

OWNER: Muhammad Ali (Database & Auth)
"""

from datetime import datetime, timezone, timedelta
from typing import Any
import asyncpg


async def get_user_by_email(conn: asyncpg.Connection, email: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        select id, email, password_hash, full_name, role, is_active,
               email_verified_at, token_version, daily_lead_cap,
               failed_login_count, locked_until, last_login_at, created_at
        from users
        where email = $1
        """,
        email,
    )


async def get_user_by_id(conn: asyncpg.Connection, user_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        select id, email, password_hash, full_name, role, is_active,
               email_verified_at, token_version, daily_lead_cap,
               failed_login_count, locked_until, last_login_at, created_at
        from users
        where id = $1
        """,
        user_id,
    )


async def create_user(
    conn: asyncpg.Connection,
    email: str,
    password_hash: str,
    full_name: str | None = None,
    role: str = "user",
    email_verified: bool = False,
    daily_lead_cap: int | None = None,
) -> asyncpg.Record:
    return await conn.fetchrow(
        """
        insert into users (email, password_hash, full_name, role, email_verified_at, daily_lead_cap)
        values ($1, $2, $3, $4, case when $5 then now() else null end, $6)
        returning id, email, full_name, role, is_active, email_verified_at, daily_lead_cap, created_at
        """,
        email,
        password_hash,
        full_name,
        role,
        email_verified,
        daily_lead_cap,
    )


async def mark_email_verified(conn: asyncpg.Connection, user_id: str) -> None:
    await conn.execute(
        """
        update users
        set email_verified_at = coalesce(email_verified_at, now())
        where id = $1
        """,
        user_id,
    )


async def record_failed_login(
    conn: asyncpg.Connection,
    user_id: str,
    max_failures: int = 5,
    lockout_minutes: int = 15,
) -> None:
    """Increment failed login attempts; lock account if threshold exceeded."""
    lock_until = datetime.now(timezone.utc) + timedelta(minutes=lockout_minutes)
    await conn.execute(
        """
        update users
        set failed_login_count = failed_login_count + 1,
            locked_until = case
                when failed_login_count + 1 >= $2 then $3
                else locked_until
            end
        where id = $1
        """,
        user_id,
        max_failures,
        lock_until,
    )


async def reset_failed_logins(conn: asyncpg.Connection, user_id: str) -> None:
    """Clear failed login count and update last login timestamp."""
    await conn.execute(
        """
        update users
        set failed_login_count = 0,
            locked_until = null,
            last_login_at = now()
        where id = $1
        """,
        user_id,
    )


async def bump_token_version(conn: asyncpg.Connection, user_id: str) -> int:
    """Increment token_version to immediately revoke all existing access tokens."""
    return await conn.fetchval(
        """
        update users
        set token_version = token_version + 1
        where id = $1
        returning token_version
        """,
        user_id,
    )


async def store_refresh_token(
    conn: asyncpg.Connection,
    token_id: str,
    user_id: str,
    family_id: str,
    token_hash: str,
    expires_at: datetime,
) -> None:
    await conn.execute(
        """
        insert into refresh_tokens (id, user_id, family_id, token_hash, expires_at)
        values ($1, $2, $3, $4, $5)
        """,
        token_id,
        user_id,
        family_id,
        token_hash,
        expires_at,
    )


async def get_refresh_token_by_hash(conn: asyncpg.Connection, token_hash: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        select id, user_id, family_id, token_hash, issued_at, expires_at,
               revoked_at, revoked_reason, replaced_by
        from refresh_tokens
        where token_hash = $1
        """,
        token_hash,
    )


async def rotate_refresh_token(
    conn: asyncpg.Connection,
    old_token_id: str,
    new_token_id: str,
    reason: str = "ROTATED",
) -> None:
    """Mark old refresh token as revoked and link replaced_by_id."""
    await conn.execute(
        """
        update refresh_tokens
        set revoked_at = now(),
            revoked_reason = $2,
            replaced_by = $3
        where id = $1
        """,
        old_token_id,
        reason,
        new_token_id,
    )


async def revoke_refresh_family(
    conn: asyncpg.Connection,
    family_id: str,
    reason: str = "REUSE_DETECTED",
) -> None:
    """Revoke all tokens in a family when reuse of a revoked token is detected."""
    await conn.execute(
        """
        update refresh_tokens
        set revoked_at = coalesce(revoked_at, now()),
            revoked_reason = coalesce(revoked_reason, $2)
        where family_id = $1
        """,
        family_id,
        reason,
    )


async def update_user_daily_cap(conn: asyncpg.Connection, user_id: str, daily_cap: int | None) -> None:
    await conn.execute(
        """
        update users
        set daily_lead_cap = $2
        where id = $1
        """,
        user_id,
        daily_cap,
    )


async def list_users(conn: asyncpg.Connection, limit: int = 50, offset: int = 0) -> list[asyncpg.Record]:
    return await conn.fetch(
        """
        select id, email, full_name, role, is_active, email_verified_at, daily_lead_cap, created_at
        from users
        order by created_at desc
        limit $1 offset $2
        """,
        limit,
        offset,
    )


async def invalidate_action_tokens(
    conn: asyncpg.Connection,
    user_id: str,
    purpose: str,
) -> None:
    """Mark any previously issued unused action tokens for this purpose as consumed."""
    await conn.execute(
        """
        update user_action_tokens
        set used_at = now()
        where user_id = $1 and purpose = $2 and used_at is null
        """,
        user_id,
        purpose,
    )


async def create_action_token(
    conn: asyncpg.Connection,
    user_id: str,
    purpose: str,
    token_hash: str,
    expires_at: datetime,
) -> None:
    await conn.execute(
        """
        insert into user_action_tokens (user_id, purpose, token_hash, expires_at)
        values ($1, $2, $3, $4)
        """,
        user_id,
        purpose,
        token_hash,
        expires_at,
    )


async def get_action_token_by_hash(
    conn: asyncpg.Connection,
    purpose: str,
    token_hash: str,
) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        select id, user_id, purpose, expires_at, used_at
        from user_action_tokens
        where purpose = $1 and token_hash = $2
        """,
        purpose,
        token_hash,
    )


async def mark_action_token_used(conn: asyncpg.Connection, token_id: str) -> asyncpg.Record | None:
    return await conn.fetchrow(
        """
        update user_action_tokens
        set used_at = now()
        where id = $1 and used_at is null
        returning id
        """,
        token_id,
    )


async def update_user_password(
    conn: asyncpg.Connection,
    user_id: str,
    password_hash: str,
) -> None:
    await conn.execute(
        """
        update users
        set password_hash = $2,
            failed_login_count = 0,
            locked_until = null
        where id = $1
        """,
        user_id,
        password_hash,
    )


async def revoke_all_user_refresh_tokens(
    conn: asyncpg.Connection,
    user_id: str,
    reason: str = "PASSWORD_CHANGED",
) -> None:
    await conn.execute(
        """
        update refresh_tokens
        set revoked_at = coalesce(revoked_at, now()),
            revoked_reason = coalesce(revoked_reason, $2)
        where user_id = $1 and revoked_at is null
        """,
        user_id,
        reason,
    )
