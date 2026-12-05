"""FastAPI dependency injection utilities.

OWNER: Muhammad Ali (Database & Auth)
"""

from typing import AsyncGenerator, Callable
import asyncpg
from fastapi import Depends, Header, Cookie, HTTPException, status
import jwt
from app.core.db import get_db_pool
from app.core.security import decode_access_token
from app.core.errors import (
    UnauthorizedError,
    ForbiddenError,
    TokenExpiredError,
    AccountLockedError,
)


async def get_db() -> AsyncGenerator[asyncpg.Connection, None]:
    """Dependency that yields a database connection from the global pool."""
    pool = get_db_pool()
    async with pool.acquire() as conn:
        yield conn


async def get_current_user(
    authorization: str | None = Header(default=None),
    access_token_cookie: str | None = Cookie(default=None, alias="access_token"),
    conn: asyncpg.Connection = Depends(get_db),
) -> dict:
    """Dependency that extracts, verifies JWT access token from Header or Cookie, and returns active user."""
    token: str | None = None

    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    elif access_token_cookie:
        token = access_token_cookie

    if not token:
        raise UnauthorizedError("Missing or malformed Authorization header or access_token cookie")

    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise TokenExpiredError("Access token expired")
    except Exception:
        raise UnauthorizedError("Invalid access token")

    user_id = payload.get("sub")
    token_version = payload.get("token_version")

    user = await conn.fetchrow(
        """
        select id, email, full_name, role, is_active, email_verified_at, token_version, daily_lead_cap, locked_until, created_at
        from users
        where id = $1
        """,
        user_id,
    )

    if not user:
        raise UnauthorizedError("User does not exist")

    if not user["is_active"]:
        raise ForbiddenError("Account is inactive")

    # If user bumped token version, all older tokens become invalid
    if user["token_version"] != token_version:
        raise UnauthorizedError("Token has been revoked")

    return dict(user)


def require_role(required_role: str) -> Callable:
    """Dependency factory ensuring current user has the required role (e.g. 'admin')."""
    async def role_checker(current_user: dict = Depends(get_current_user)) -> dict:
        if current_user.get("role") != required_role:
            raise ForbiddenError(f"Action requires '{required_role}' privileges")
        return current_user

    return role_checker
