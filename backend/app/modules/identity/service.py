"""Authentication and session lifecycle business logic.

Implements Argon2 verification, lockout, refresh token rotation, and reuse detection.
OWNER: Muhammad Ali (Database & Auth)
"""

from datetime import datetime, timezone
import asyncpg
from app.core.config import settings
from app.core.errors import (
    AppError,
    InvalidCredentialsError,
    AccountLockedError,
    UnauthorizedError,
    TokenExpiredError,
    TokenRevokedError,
    TokenReuseDetectedError,
)
from app.core.security import (
    hash_password,
    verify_password,
    hash_token,
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from app.modules.identity import repository
from app.modules.identity.schemas import TokenResponse, UserResponse


async def register_user(
    conn: asyncpg.Connection,
    email: str,
    password: str,
    full_name: str | None = None,
    role: str = "user",
) -> UserResponse:
    existing = await repository.get_user_by_email(conn, email)
    if existing:
        raise AppError("EMAIL_ALREADY_EXISTS", "A user with this email already exists", 409)

    hashed_pw = hash_password(password)
    user = await repository.create_user(conn, email, hashed_pw, full_name, role)
    return UserResponse(
        id=user["id"],
        email=user["email"],
        full_name=user["full_name"],
        role=user["role"],
        is_active=user["is_active"],
        daily_lead_cap=user["daily_lead_cap"],
        created_at=user["created_at"],
    )


async def login_user(
    conn: asyncpg.Connection,
    email: str,
    password: str,
) -> tuple[TokenResponse, UserResponse]:
    user = await repository.get_user_by_email(conn, email)
    if not user or not user["password_hash"]:
        raise InvalidCredentialsError()

    now = datetime.now(timezone.utc)
    # Check account lockout
    if user["locked_until"] and user["locked_until"] > now:
        raise AccountLockedError(f"Account locked until {user['locked_until'].isoformat()}")

    # Verify password
    if not verify_password(password, user["password_hash"]):
        await repository.record_failed_login(
            conn,
            str(user["id"]),
            max_failures=settings.MAX_FAILED_LOGINS,
            lockout_minutes=settings.ACCOUNT_LOCKOUT_MINUTES,
        )
        raise InvalidCredentialsError()

    if not user["is_active"]:
        raise AppError("ACCOUNT_INACTIVE", "Your account is disabled", 403)

    # Success: reset failed logins
    await repository.reset_failed_logins(conn, str(user["id"]))

    # Generate token pair
    access_token, _ = create_access_token(
        user_id=str(user["id"]),
        email=user["email"],
        role=user["role"],
        token_version=user["token_version"],
    )
    raw_refresh, token_id, family_id, exp_at = create_refresh_token(user_id=str(user["id"]))
    token_hash = hash_token(raw_refresh)

    await repository.store_refresh_token(
        conn,
        token_id=token_id,
        user_id=str(user["id"]),
        family_id=family_id,
        token_hash=token_hash,
        expires_at=exp_at,
    )

    tokens = TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="Bearer",
        expires_in=settings.AUTH_TOKEN_LIFE,
    )

    user_info = UserResponse(
        id=user["id"],
        email=user["email"],
        full_name=user["full_name"],
        role=user["role"],
        is_active=user["is_active"],
        daily_lead_cap=user["daily_lead_cap"],
        created_at=user["created_at"],
    )

    return tokens, user_info


async def refresh_session(
    conn: asyncpg.Connection,
    raw_refresh_token: str,
) -> TokenResponse:
    """Validate refresh token with reuse detection and issue rotated new pair."""
    try:
        payload = decode_refresh_token(raw_refresh_token)
    except Exception:
        raise UnauthorizedError("Invalid or expired refresh token")

    token_hash = hash_token(raw_refresh_token)
    stored_token = await repository.get_refresh_token_by_hash(conn, token_hash)

    if not stored_token:
        raise UnauthorizedError("Refresh token not found")

    user_id = str(stored_token["user_id"])
    family_id = str(stored_token["family_id"])

    # REUSE DETECTION: If this token was already revoked, someone is replaying it!
    # Immediately revoke the entire token family.
    if stored_token["revoked_at"] is not None:
        await repository.revoke_refresh_family(conn, family_id, reason="REUSE_DETECTED")
        raise TokenReuseDetectedError()

    now = datetime.now(timezone.utc)
    if stored_token["expires_at"] < now:
        raise TokenExpiredError("Refresh token has expired")

    user = await repository.get_user_by_id(conn, user_id)
    if not user or not user["is_active"]:
        raise UnauthorizedError("User is no longer active")

    # Generate new pair in the SAME family
    new_raw_refresh, new_token_id, _, new_exp_at = create_refresh_token(
        user_id=user_id,
        family_id=family_id,
    )
    new_token_hash = hash_token(new_raw_refresh)

    # Rotate: store new, revoke old with replaced_by_id
    await repository.store_refresh_token(
        conn,
        token_id=new_token_id,
        user_id=user_id,
        family_id=family_id,
        token_hash=new_token_hash,
        expires_at=new_exp_at,
    )
    await repository.rotate_refresh_token(
        conn,
        old_token_id=str(stored_token["id"]),
        new_token_id=new_token_id,
        reason="ROTATED",
    )

    new_access_token, _ = create_access_token(
        user_id=user_id,
        email=user["email"],
        role=user["role"],
        token_version=user["token_version"],
    )

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_raw_refresh,
        token_type="Bearer",
        expires_in=settings.AUTH_TOKEN_LIFE,
    )


async def logout_session(conn: asyncpg.Connection, raw_refresh_token: str) -> None:
    token_hash = hash_token(raw_refresh_token)
    stored = await repository.get_refresh_token_by_hash(conn, token_hash)
    if stored and stored["revoked_at"] is None:
        await conn.execute(
            """
            update refresh_tokens
            set revoked_at = now(), revoked_reason = 'LOGOUT'
            where id = $1
            """,
            stored["id"],
        )


async def logout_all_sessions(conn: asyncpg.Connection, user_id: str) -> None:
    """Bump token_version and revoke all refresh tokens for this user."""
    await repository.bump_token_version(conn, user_id)
    await conn.execute(
        """
        update refresh_tokens
        set revoked_at = coalesce(revoked_at, now()), revoked_reason = 'LOGOUT_ALL'
        where user_id = $1 and revoked_at is null
        """,
        user_id,
    )
