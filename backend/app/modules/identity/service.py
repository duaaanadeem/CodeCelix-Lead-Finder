"""Authentication and session lifecycle business logic.

Implements Argon2 verification, lockout, refresh token rotation, and reuse detection.
OWNER: Muhammad Ali (Database & Auth)
"""

from datetime import datetime, timezone, timedelta
import logging
import secrets
import asyncpg
from app.core.config import settings
from app.core.limits import get_limit
from app.core.mailer import (
    is_smtp_configured,
    send_password_reset_email,
    send_verification_email,
)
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


def _to_user_response(user: asyncpg.Record) -> UserResponse:
    return UserResponse(
        id=user["id"],
        email=user["email"],
        full_name=user["full_name"],
        role=user["role"],
        is_active=user["is_active"],
        email_verified=user["email_verified_at"] is not None,
        daily_lead_cap=user["daily_lead_cap"],
        created_at=user["created_at"],
    )


async def _issue_user_session(
    conn: asyncpg.Connection,
    user: asyncpg.Record,
) -> tuple[TokenResponse, UserResponse]:
    user_id = str(user["id"])
    access_token, _ = create_access_token(
        user_id=user_id,
        email=user["email"],
        role=user["role"],
        token_version=user["token_version"],
    )
    raw_refresh, token_id, family_id, exp_at = create_refresh_token(user_id=user_id)
    await repository.store_refresh_token(
        conn,
        token_id=token_id,
        user_id=user_id,
        family_id=family_id,
        token_hash=hash_token(raw_refresh),
        expires_at=exp_at,
    )
    tokens = TokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        token_type="Bearer",
        expires_in=settings.AUTH_TOKEN_LIFE,
    )
    return tokens, _to_user_response(user)


EMAIL_VERIFY_TTL_HOURS = 24
logger = logging.getLogger(__name__)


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
    initial_cap: int | None = None
    if role != "admin":
        initial_cap = int(await get_limit("daily_lead_cap_per_user", default=500, conn=conn))

    if not settings.REQUIRE_EMAIL_VERIFICATION:
        user = await repository.create_user(
            conn,
            email,
            hashed_pw,
            full_name,
            role,
            email_verified=True,
            daily_lead_cap=initial_cap,
        )
        return _to_user_response(user)

    if not is_smtp_configured():
        raise AppError(
            "EMAIL_SERVICE_UNAVAILABLE",
            "Email verification is enabled, but SMTP is not configured.",
            503,
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=EMAIL_VERIFY_TTL_HOURS)

    async with conn.transaction():
        user = await repository.create_user(
            conn,
            email,
            hashed_pw,
            full_name,
            role,
            email_verified=False,
            daily_lead_cap=initial_cap,
        )
        await repository.create_action_token(
            conn,
            user_id=str(user["id"]),
            purpose="EMAIL_VERIFY",
            token_hash=token_hash,
            expires_at=expires_at,
        )
        try:
            await send_verification_email(user["email"], user["full_name"], raw_token)
        except Exception as exc:
            logger.warning("Failed to send verification email to %s: %s", email, exc)
            raise AppError(
                "EMAIL_DELIVERY_FAILED",
                "Could not send verification email. Please check the email address and try again.",
                502,
            )

    return _to_user_response(user)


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

    if settings.REQUIRE_EMAIL_VERIFICATION and user["email_verified_at"] is None:
        raise AppError(
            "EMAIL_NOT_VERIFIED",
            "Please verify your email address before signing in. Check your inbox or request a new verification link.",
            403,
        )

    # Success: reset failed logins
    await repository.reset_failed_logins(conn, str(user["id"]))

    return await _issue_user_session(conn, user)


async def verify_email_with_token(conn: asyncpg.Connection, raw_token: str) -> None:
    """Verify user email address using a one-time EMAIL_VERIFY token."""
    token_hash = hash_token(raw_token)
    record = await repository.get_action_token_by_hash(conn, "EMAIL_VERIFY", token_hash)
    now = datetime.now(timezone.utc)

    if not record or record["used_at"] is not None or record["expires_at"] <= now:
        raise AppError("INVALID_VERIFICATION_TOKEN", "Verification link is invalid or has expired", 400)

    user_id = str(record["user_id"])
    user = await repository.get_user_by_id(conn, user_id)
    if not user or not user["is_active"]:
        raise AppError("ACCOUNT_INACTIVE", "Your account is disabled", 403)

    async with conn.transaction():
        consumed = await repository.mark_action_token_used(conn, str(record["id"]))
        if not consumed:
            raise AppError("INVALID_VERIFICATION_TOKEN", "Verification link has already been used", 400)
        await repository.mark_email_verified(conn, user_id)


async def resend_verification_email(conn: asyncpg.Connection, email: str) -> str:
    """Re-send a 24-hour verification email when the account exists and is unverified."""
    generic_message = "If an unverified account with that email exists, a new verification link has been sent."
    user = await repository.get_user_by_email(conn, email)
    if not user or not user["is_active"] or user["email_verified_at"] is not None:
        return generic_message

    if not is_smtp_configured():
        raise AppError(
            "EMAIL_SERVICE_UNAVAILABLE",
            "Email delivery is currently unavailable because SMTP is not configured.",
            503,
        )

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(hours=EMAIL_VERIFY_TTL_HOURS)

    async with conn.transaction():
        await repository.invalidate_action_tokens(conn, str(user["id"]), "EMAIL_VERIFY")
        await repository.create_action_token(
            conn,
            user_id=str(user["id"]),
            purpose="EMAIL_VERIFY",
            token_hash=token_hash,
            expires_at=expires_at,
        )
        try:
            await send_verification_email(user["email"], user["full_name"], raw_token)
        except Exception as exc:
            logger.warning("Failed to resend verification email to %s: %s", email, exc)
            raise AppError(
                "EMAIL_DELIVERY_FAILED",
                "Could not send verification email. Please try again shortly.",
                502,
            )

    return generic_message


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


PASSWORD_RESET_TTL_MINUTES = 30


async def logout_all_sessions(conn: asyncpg.Connection, user_id: str) -> None:
    """Bump token_version and revoke all refresh tokens for this user."""
    await repository.bump_token_version(conn, user_id)
    await repository.revoke_all_user_refresh_tokens(conn, user_id, reason="LOGOUT_ALL")


async def request_password_reset(
    conn: asyncpg.Connection,
    email: str,
) -> tuple[str, str | None]:
    """Create a one-time PASSWORD_RESET token; return token only outside production."""
    generic_message = "If an account with that email exists, password reset instructions have been generated."
    user = await repository.get_user_by_email(conn, email)
    if not user or not user["is_active"]:
        return generic_message, None

    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_token(raw_token)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES)

    async with conn.transaction():
        await repository.invalidate_action_tokens(conn, str(user["id"]), "PASSWORD_RESET")
        await repository.create_action_token(
            conn,
            user_id=str(user["id"]),
            purpose="PASSWORD_RESET",
            token_hash=token_hash,
            expires_at=expires_at,
        )

    if is_smtp_configured():
        try:
            await send_password_reset_email(user["email"], user["full_name"], raw_token)
        except Exception as exc:
            logger.warning("Failed to send password reset email to %s: %s", email, exc)
            raise AppError(
                "EMAIL_DELIVERY_FAILED",
                "Could not send password reset email. Please try again shortly.",
                502,
            )
        return generic_message, None

    dev_token = raw_token if settings.ENVIRONMENT != "production" else None
    return generic_message, dev_token


async def reset_password_with_token(
    conn: asyncpg.Connection,
    raw_token: str,
    new_password: str,
) -> None:
    """Verify PASSWORD_RESET token, update password, and revoke existing sessions."""
    token_hash = hash_token(raw_token)
    record = await repository.get_action_token_by_hash(conn, "PASSWORD_RESET", token_hash)
    now = datetime.now(timezone.utc)

    if not record or record["used_at"] is not None or record["expires_at"] <= now:
        raise AppError("INVALID_RESET_TOKEN", "Reset link is invalid or has expired", 400)

    user_id = str(record["user_id"])
    user = await repository.get_user_by_id(conn, user_id)
    if not user or not user["is_active"]:
        raise AppError("ACCOUNT_INACTIVE", "Your account is disabled", 403)

    new_hash = hash_password(new_password)

    async with conn.transaction():
        consumed = await repository.mark_action_token_used(conn, str(record["id"]))
        if not consumed:
            raise AppError("INVALID_RESET_TOKEN", "Reset link has already been used", 400)
        await repository.update_user_password(conn, user_id, new_hash)
        await repository.bump_token_version(conn, user_id)
        await repository.revoke_all_user_refresh_tokens(conn, user_id, reason="PASSWORD_CHANGED")


async def change_password(
    conn: asyncpg.Connection,
    user_id: str,
    current_password: str,
    new_password: str,
) -> tuple[TokenResponse, UserResponse]:
    """Verify current password, rotate password, revoke old tokens, and issue fresh session."""
    user = await repository.get_user_by_id(conn, user_id)
    if not user or not user["password_hash"] or not verify_password(current_password, user["password_hash"]):
        raise InvalidCredentialsError("Current password is incorrect")

    if not user["is_active"]:
        raise AppError("ACCOUNT_INACTIVE", "Your account is disabled", 403)

    new_hash = hash_password(new_password)
    async with conn.transaction():
        await repository.update_user_password(conn, user_id, new_hash)
        await repository.bump_token_version(conn, user_id)
        await repository.revoke_all_user_refresh_tokens(conn, user_id, reason="PASSWORD_CHANGED")

    updated_user = await repository.get_user_by_id(conn, user_id)
    return await _issue_user_session(conn, updated_user)
