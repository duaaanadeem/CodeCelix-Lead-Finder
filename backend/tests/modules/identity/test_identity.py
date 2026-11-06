"""Unit tests for identity module and core security utilities.

OWNER: Muhammad Ali (Database & Auth)
"""

import pytest
import httpx
from app.core.security import (
    hash_password,
    verify_password,
    hash_token,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    decode_refresh_token,
)
from app.core.phone import normalize_e164, is_mobile
from app.main import app
from app.core.db import init_db_pool, close_db_pool


def test_password_hashing():
    pw = "SuperSecurePassword2026!"
    hashed = hash_password(pw)
    assert hashed != pw
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_token_hashing():
    token = "some-refresh-token-string"
    h1 = hash_token(token)
    h2 = hash_token(token)
    assert h1 == h2
    assert len(h1) == 64  # SHA-256 hex


def test_access_token_creation_and_decoding():
    token, exp = create_access_token(
        user_id="11111111-1111-1111-1111-111111111111",
        email="test@example.com",
        role="user",
        token_version=0,
    )
    payload = decode_access_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["email"] == "test@example.com"
    assert payload["role"] == "user"
    assert payload["type"] == "access"


def test_refresh_token_creation_and_decoding():
    token, token_id, family_id, exp = create_refresh_token(
        user_id="11111111-1111-1111-1111-111111111111",
    )
    payload = decode_refresh_token(token)
    assert payload["sub"] == "11111111-1111-1111-1111-111111111111"
    assert payload["jti"] == token_id
    assert payload["family_id"] == family_id
    assert payload["type"] == "refresh"


def test_phone_normalization_and_mobile_check():
    # UAE numbers
    assert normalize_e164("050 123 4567", country_hint="AE") == "+971501234567"
    assert is_mobile("+971501234567", country_hint="AE") is True
    # UK numbers
    assert normalize_e164("07123 456789", country_hint="GB") == "+447123456789"
    # Invalid numbers
    assert normalize_e164("invalid", country_hint="AE") is None
    assert is_mobile("invalid", country_hint="AE") is False


@pytest.mark.asyncio
async def test_cookie_authentication_flow():
    await init_db_pool()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # 1. Login with user created earlier
            login_res = await client.post("/v1/auth/login", json={
                "email": "ali@codecelix.com",
                "password": "SuperPassword123!",
            })
            assert login_res.status_code == 200
            # Check Set-Cookie headers
            cookies = login_res.cookies
            assert "access_token" in cookies
            assert "refresh_token" in cookies

            # 2. Access /v1/auth/me using ONLY cookies (NO Authorization header)
            me_res = await client.get("/v1/auth/me")
            assert me_res.status_code == 200
            assert me_res.json()["email"] == "ali@codecelix.com"

            # 3. Refresh using ONLY the cookie
            ref_res = await client.post("/v1/auth/refresh")
            assert ref_res.status_code == 200
            assert "access_token" in ref_res.cookies
            assert "refresh_token" in ref_res.cookies

            # 4. Logout clears cookies
            logout_res = await client.post("/v1/auth/logout")
            assert logout_res.status_code == 200
    finally:
        await close_db_pool()
