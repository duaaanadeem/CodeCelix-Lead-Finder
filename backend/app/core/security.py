"""Security utilities: password hashing, token hashing, and JWT encode/decode.

OWNER: Muhammad Ali (Database & Auth)
"""

import hashlib
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from app.core.config import settings

_ph = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=1,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _ph.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against an Argon2id hash."""
    try:
        return _ph.verify(hashed_password, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_token(raw_token: str) -> str:
    """Compute the SHA-256 hex digest of a token string.
    
    Database stores only the SHA-256 hex of refresh tokens to prevent token theft.
    """
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    user_id: str,
    email: str,
    role: str,
    token_version: int,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    """Generate a signed JWT access token.
    
    Returns (token, expires_at_datetime).
    """
    now = datetime.now(timezone.utc)
    lifetime = expires_delta or timedelta(seconds=settings.AUTH_TOKEN_LIFE)
    expires_at = now + lifetime

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "token_version": token_version,
        "iat": now,
        "exp": expires_at,
        "type": "access",
        "jti": str(uuid.uuid4()),
    }

    token = jwt.encode(payload, settings.AUTH_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, expires_at


def create_refresh_token(
    user_id: str,
    family_id: str | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, str, datetime]:
    """Generate a signed JWT refresh token.
    
    Returns (raw_token, token_jti, family_id, expires_at_datetime).
    """
    now = datetime.now(timezone.utc)
    lifetime = expires_delta or timedelta(seconds=settings.REFRESH_TOKEN_LIFE)
    expires_at = now + lifetime
    token_id = str(uuid.uuid4())
    fam_id = family_id or str(uuid.uuid4())

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "jti": token_id,
        "family_id": fam_id,
        "iat": now,
        "exp": expires_at,
        "type": "refresh",
    }

    raw_token = jwt.encode(payload, settings.REFRESH_SECRET, algorithm=settings.JWT_ALGORITHM)
    return raw_token, token_id, fam_id, expires_at


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an access token. Raises jwt.PyJWTError on failure."""
    return jwt.decode(
        token,
        settings.AUTH_SECRET,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "type"], "verify_exp": True},
    )


def decode_refresh_token(token: str) -> dict[str, Any]:
    """Decode and validate a refresh token. Raises jwt.PyJWTError on failure."""
    return jwt.decode(
        token,
        settings.REFRESH_SECRET,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "type", "jti", "family_id"], "verify_exp": True},
    )
